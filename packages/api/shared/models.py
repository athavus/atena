from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, relationship, sessionmaker
from sqlalchemy.sql import func

from shared.config import settings

DATABASE_URL = settings.DATABASE_URL
if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=10,
        max_overflow=20,
    )
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    name = Column(String, nullable=True)
    profile_pic = Column(LargeBinary, nullable=True)

    redacoes = relationship("Redacao", back_populates="owner")


class Redacao(Base):
    __tablename__ = "redacoes"

    id = Column(Integer, primary_key=True, index=True)
    tema = Column(String, index=True)
    texto_redacao = Column(Text, nullable=False)
    status = Column(String, default="PENDENTE")
    resultado_json = Column(JSON, nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    criado_em = Column(DateTime(timezone=True), server_default=func.now())
    
    owner = relationship("User", back_populates="redacoes")



