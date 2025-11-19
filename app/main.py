from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import router as product_router, upload_router

app = FastAPI(title="Product API for Legacy DB")

# Cấu hình CORS (Cho phép Frontend gọi)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # Trong production nên set domain cụ thể
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(product_router)
app.include_router(upload_router)

@app.get("/")
def root():
    return {"message": "API is running"}

# Để chạy: uvicorn app.main:app --reload