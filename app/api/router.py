from fastapi import APIRouter

from app.api import datasets, passport
from app.api import datasets, diff, passport
from app.api import datasets, diff, passport, transformations

api_router = APIRouter()
api_router.include_router(transformations.router)
api_router.include_router(diff.router)
api_router.include_router(datasets.router)
api_router.include_router(passport.router)