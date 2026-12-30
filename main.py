
# -*- coding: utf-8 -*-
"""
ДЗ: Работа с API и сервером. Часть 2.
FastAPI: GET /products/, GET /products/{id}, кэширование /products/ (60 сек),
GET /statistics — общее количество товаров.

Запуск: python main.py
Swagger: http://127.0.0.1:8000/docs
"""

import json
import time

import psycopg
import uvicorn
from fastapi import FastAPI, HTTPException
from sqlalchemy import (String, Integer, Numeric, ForeignKey,
                        create_engine, select, func)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session

# ---------------------------------------------------------------
# Подключение к PostgreSQL
# ---------------------------------------------------------------
DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 5432,
    "dbname": "northwind",
    "user": "postgres",
    "password": "ВАШ_ПАРОЛЬ",   # впишите настоящий пароль локально!
}

DATABASE_URL = (
    f"postgresql+psycopg://{DB_CONFIG['user']}:{DB_CONFIG['password']}"
    f"@{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['dbname']}"
)

engine = create_engine(DATABASE_URL)


# ---------------------------------------------------------------
# Модели SQLAlchemy
# ---------------------------------------------------------------
class Base(DeclarativeBase):
    pass


class Brand(Base):
    __tablename__ = "brands"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(120), nullable=False)
    brand_id: Mapped[int] = mapped_column(ForeignKey("brands.id"), nullable=False)
    price: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    stock: Mapped[int] = mapped_column(Integer, nullable=False)


# ---------------------------------------------------------------
# Создание таблиц и первичная загрузка данных
# ---------------------------------------------------------------
def init_db() -> None:
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        count = session.scalar(select(func.count(Product.id)))
    if count:
        print("Данные уже загружены — пропускаем импорт")
        return

    try:
        with open("products.json", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        print("products.json не найден — работаем с пустой базой")
        return

    brand_cache: dict[str, Brand] = {}
    with Session(engine) as session:
        for item in data:
            brand_name = item.get("brand", "Без бренда")
            if brand_name not in brand_cache:
                brand = Brand(name=brand_name)
                session.add(brand)
                session.flush()
                brand_cache[brand_name] = brand
            session.add(Product(
                title=item["title"],
                category=item.get("category", "Разное"),
                brand_id=brand_cache[brand_name].id,
                price=item.get("price", 0),
                stock=item.get("stock", 0),
            ))
        session.commit()
    print(f"База заполнена: {len(brand_cache)} брендов, {len(data)} товаров")


# ---------------------------------------------------------------
# Приложение FastAPI
# ---------------------------------------------------------------
app = FastAPI(title="Products API", description="ДЗ: API и сервер, часть 2")

# --- Кэш (in-memory, самый простой вариант из задания) ---
CACHE_TTL = 60  # секунд
_cache: dict = {"data": None, "ts": 0.0}


def get_cached_products() -> list[dict]:
    """Отдаёт список товаров из кэша, если ему меньше 60 секунд,
    иначе читает базу и обновляет кэш."""
    now = time.time()
    if _cache["data"] is not None and now - _cache["ts"] < CACHE_TTL:
        print("Кэш: данные взяты из кэша")
        return _cache["data"]

    print("Кэш: промах, читаем базу")
    with Session(engine) as session:
        rows = session.execute(
            select(Product.id, Product.title, Product.category,
                   Brand.name, Product.price, Product.stock)
            .join(Brand, Product.brand_id == Brand.id)
            .order_by(Product.id)
        ).all()
    result = [
        {
            "id": r[0],
            "title": r[1],
            "category": r[2],
            "brand": r[3],
            "price": float(r[4]),
            "stock": r[5],
        }
        for r in rows
    ]
    _cache["data"] = result
    _cache["ts"] = now
    return result


def invalidate_cache() -> None:
    """Сбрасываем кэш, чтобы новые данные не потерялись."""
    _cache["data"] = None
    _cache["ts"] = 0.0


@app.get("/")
def root():
    return {
        "message": "Products API. Документация: http://127.0.0.1:8000/docs"
    }


@app.get("/products/")
def get_products():
    """01. Список товаров (кэшируется на 60 секунд)."""
    return get_cached_products()


@app.get("/products/{product_id}")
def get_product(product_id: int):
    """01. Один товар по ID."""
    with Session(engine) as session:
        row = session.execute(
            select(Product, Brand.name)
            .join(Brand, Product.brand_id == Brand.id)
            .where(Product.id == product_id)
        ).first()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Товар с id={product_id} не найден")

    product, brand_name = row
    print(f"GET /products/{product_id}: {product.title}")
    return {
        "id": product.id,
        "title": product.title,
        "category": product.category,
        "brand": brand_name,
        "price": float(product.price),
        "stock": product.stock,
    }


@app.get("/statistics")
def get_statistics():
    """03. Общее количество товаров в базе."""
    with Session(engine) as session:
        total = session.scalar(select(func.count(Product.id))) or 0
        brands = session.scalar(select(func.count(Brand.id))) or 0

    print(f"GET /statistics: товаров {total}, брендов {brands}")
    return {"total_products": total, "total_brands": brands}


if __name__ == "__main__":
    init_db()
    print("Сервер: http://127.0.0.1:8000  |  Swagger: http://127.0.0.1:8000/docs")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
