from fastapi import APIRouter, Depends, File, UploadFile, HTTPException
from app.config import get_db_client
from app.services import ProductService
from app.models import ProductRequest, ProductResponse
from supabase import Client
from fastapi import BackgroundTasks
from typing import Optional
import uuid
from fastapi import Query
import json

router = APIRouter(prefix="/api/products", tags=["Products"])
upload_router = APIRouter(prefix="/api/upload", tags=["Upload"])
def get_service(db: Client = Depends(get_db_client)) -> ProductService:
    return ProductService(db)

@router.get("", response_model=dict)
async def list_products(
    # 1. Đổi int -> str và set default là "1"
    # Query(...) giúp hiển thị docs đẹp hơn
    page: Optional[str] = Query("1", description="Page number"), 
    limit: int = 10, 
    q: Optional[str] = None,
    service: ProductService = Depends(get_service)
):
    # 2. Logic tự xử lý (Sanitize Input)
    # Nếu page là rỗng, hoặc không phải số, hoặc < 1 -> ép về 1
    if not page or not page.isdigit():
        current_page = 1
    else:
        current_page = int(page)
        if current_page < 1: current_page = 1

    # 3. Tính offset dựa trên current_page đã xử lý
    offset = (current_page - 1) * limit
    
    query = service.db.table("products").select(
        "id, title, brand, created_at, images:product_images(url), variants:product_variations(origin_price, price_after_discount)"
    )
    
    if q:
        query = query.ilike("title", f"%{q}%")

    # Thực hiện query
    res = query.range(offset, offset + limit - 1).order("created_at", desc=True).execute()
    
    items = []
    for row in res.data:
        # --- LOGIC TÍNH GIÁ HIỂN THỊ ---
        display_price = 0
        sale_price = None
        
        variants = row.get('variants', [])
        if variants and len(variants) > 0:
            first_var = variants[0]
            display_price = first_var.get('origin_price') or 0
            sale_price = first_var.get('price_after_discount')

        items.append({
            "id": row['id'],
            "name": row['title'],
            "brand": row.get('brand'),
            
            "base_price": display_price, 
            "sale_price": sale_price,
            
            "thumbnail": row['images'][0]['url'] if row.get('images') else None,
            "variants_count": len(variants),
            "created_at": row['created_at']
        })

    return {
        "data": items,
        "pagination": {"total": res.count if res.count else len(items), "page": page, "limit": limit}
    }

@router.get("/{id}", response_model=ProductResponse)
async def get_product(id: int, service: ProductService = Depends(get_service)):
    return await service.get_product_detail(id)

@router.post("", status_code=201)
async def create_product(
    payload: ProductRequest, 
    background_tasks: BackgroundTasks, # <--- Inject vào đây
    service: ProductService = Depends(get_service)
):
    print("="*30)
    print("⬇️ DỮ LIỆU FE GỬI LÊN (Raw Payload):")
    
    # Cách 1: In dạng Dictionary (đơn giản)
    print(payload.model_dump())
    # 1. Tạo sản phẩm (Nhanh)
    new_id = await service.create_product(payload)
    
    # 2. Đăng ký tác vụ chạy ngầm (User không phải chờ bước này)
    background_tasks.add_task(service.sync_embedding, new_id)
    
    return {"id": new_id, "message": "Product created, embedding in background"}

@router.put("/{id}")
async def update_product(
    id: int, 
    payload: ProductRequest, 
    background_tasks: BackgroundTasks, # <--- Inject vào đây
    service: ProductService = Depends(get_service)
):
    # 1. Update dữ liệu (Nhanh)
    await service.update_product(id, payload)
    
    # 2. Đăng ký chạy lại embedding vì dữ liệu đã đổi
    background_tasks.add_task(service.sync_embedding, id)
    
    return {"id": id, "message": "Product updated, re-embedding in background"}

@router.delete("/{id}")
async def delete_product(id: int, service: ProductService = Depends(get_service)):
    service.db.table("products").delete().eq("id", id).execute()
    return {"message": "Product deleted"}

@upload_router.post("")
async def upload_file(
    file: UploadFile = File(...),
    service: ProductService = Depends(get_service)
):
    # Kiểm tra định dạng file (Optional)
    if file.content_type not in ["image/jpeg", "image/png", "image/webp"]:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file ảnh (JPEG, PNG, WEBP)")

    # Tạo tên file ngẫu nhiên để không bị trùng
    file_ext = file.filename.split(".")[-1]
    file_name = f"{uuid.uuid4()}.{file_ext}"
    bucket_name = "product-images" # Phải trùng tên Bucket ở Bước 1

    try:
        # Đọc file
        content = await file.read()
        
        # Upload lên Supabase Storage
        service.db.storage.from_(bucket_name).upload(
            path=file_name,
            file=content,
            file_options={"content-type": file.content_type}
        )
        
        # Lấy Public URL để trả về cho Frontend
        public_url = service.db.storage.from_(bucket_name).get_public_url(file_name)
        
        # Lưu ý: Ở bước này CHƯA LƯU vào bảng product_images. 
        # Frontend sẽ cầm URL này gửi vào API create_product sau.
        return {"url": public_url}

    except Exception as e:
        print(f"Upload error: {str(e)}")
        raise HTTPException(status_code=500, detail="Lỗi upload ảnh lên Supabase")