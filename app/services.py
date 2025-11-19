import json
from fastapi import HTTPException
from supabase import Client
from app.models import ProductRequest
from app.utils import generate_embedding

class ProductService:
    def __init__(self, db: Client):
        self.db = db
                     
    # --- HELPER: MAPPING FUNCTIONS ---
    def _extract_attribute_value(self, attributes: list, key_name: str) -> str:
        """
        Hàm helper: Tìm kiếm value trong mảng general_attributes dựa theo name
        Ví dụ: Tìm 'Giới tính' -> Trả về 'Nam'
        """
        if not attributes:
            return None
        
        # Duyệt qua list để tìm
        for attr in attributes:
            # So sánh không phân biệt hoa thường cho chắc ăn
            if attr.name.lower() == key_name.lower():
                return attr.value
        return None
    
    def _serialize_extra_data(self, data: ProductRequest) -> dict:
        """
        Gói các trường JSON mới vào các cột Text cũ (style, ingredients)
        """
        # Map 'general_attributes' -> cột 'ingredients'
        ingredients_json = json.dumps([attr.dict() for attr in data.general_attributes], ensure_ascii=False)
        
        # Map cấu hình biến thể -> cột 'style'
        style_json = json.dumps({
        "has_variants": data.has_variants,
        "variant_options": [opt.dict() for opt in data.variant_options],
        "base_sku": data.base_sku,
        "base_stock": data.base_stock,
        "base_price": data.base_price  # <--- GIẤU VÀO ĐÂY
    }, ensure_ascii=False)

        return {
            "ingredients": ingredients_json,
            "style": style_json
        }

    def _deserialize_extra_data(self, db_row: dict) -> dict:
        """
        Giải nén dữ liệu từ cột Text cũ ra JSON chuẩn
        """
        try:
            style_data = json.loads(db_row.get("style") or "{}")
        except: style_data = {}

        try:
            ingredients_data = json.loads(db_row.get("ingredients") or "[]")
        except: ingredients_data = []

        return style_data, ingredients_data

    
    async def sync_embedding(self, product_id: int):
        """
        Hàm này chạy ngầm: 
        1. Đọc full data sản phẩm
        2. Tạo đoạn văn context
        3. Vector hóa & Lưu DB
        """
        print(f"--- Bắt đầu Embedding cho Product ID: {product_id} ---")
        
        # 1. Lấy dữ liệu đầy đủ từ DB
        try:
            data = await self.get_product_detail(product_id) # Tận dụng hàm đã viết
        except:
            return # Nếu ko tìm thấy sp thì bỏ qua
            
        # 2. Xây dựng nội dung để Embedding (Context Building)
        # Gom tất cả thông tin quan trọng vào 1 chuỗi văn bản
        
        # Gom tên các biến thể (Ví dụ: Màu Đỏ Size S, Màu Xanh Size M...)
        variant_texts = [f"{v['name']} ({v['sku']})" for v in data['variants']]
        variants_str = ", ".join(variant_texts)
        
        # Gom thông số kỹ thuật
        specs_str = ", ".join([f"{attr['name']}: {attr['value']}" for attr in data['general_attributes']])
        
        # Template văn bản cuối cùng để AI hiểu
        embedding_text = f"""
        Tên sản phẩm: {data['name']}
        Thương hiệu: {data['brand']}
        Mô tả ngắn: {data['short_description']}
        Chi tiết: {data['description']}
        Thông số kỹ thuật: {specs_str}
        Các phiên bản hiện có: {variants_str}
        """.strip()
        
        # 3. Tạo Vector
        vector = generate_embedding(embedding_text)
        
        # 4. Lưu vào bảng product_embedding
        # Kiểm tra xem đã có record chưa để Insert hoặc Update
        existing = self.db.table("product_embedding").select("id").eq("product_id", product_id).execute()
        
        payload = {
            "product_id": product_id,
            "embedding": vector # Supabase vector type nhận list float
        }
        
        if existing.data:
            # Update
            emb_id = existing.data[0]['id']
            self.db.table("product_embedding").update(payload).eq("id", emb_id).execute()
        else:
            # Insert
            self.db.table("product_embedding").insert(payload).execute()
            
        print(f"--- Đã Embedding xong cho Product ID: {product_id} ---")

    # --- CRUD OPERATIONS ---

    async def create_product(self, payload: ProductRequest) -> int:
        # 1. Chuẩn bị dữ liệu cho bảng PRODUCTS (Parent)
        # Nhặt dữ liệu từ general_attributes
        longevity_val = self._extract_attribute_value(payload.general_attributes, "Độ lưu hương")
        gender_val = self._extract_attribute_value(payload.general_attributes, "Giới tính")
        family_val = self._extract_attribute_value(payload.general_attributes, "Nhóm hương")
        style_val = self._extract_attribute_value(payload.general_attributes, "Phong cách")
        concentration_val = self._extract_attribute_value(payload.general_attributes, "Nồng độ")
        ingredients_json = json.dumps([a.dict() for a in payload.general_attributes], ensure_ascii=False)

        def _to_int(value):
                    if value is None or value == "":
                        return None
                    try:
                        return int(float(value))
                    except:
                        return None
        product_data = {
            "title": payload.name,
            "brand": payload.brand,
            "summary": payload.short_description,
            "full_description": payload.description,
            
            # --- CÁC CỘT ĐÃ ĐƯỢC KHỚP ĐÚNG ---
            "longevity": longevity_val,       # "Lâu – 6 đến 8 tiếng"
            "gender": gender_val,             # "Nam"
            "fragrance_family": family_val,   # "Hương biển – Gỗ thơm"
            "style": style_val,               # "Năng động, Lịch lãm..."
            "concentration": concentration_val,
            
            "ingredients": ingredients_json,  # Lưu backup JSON vào đây
            
            # url text null -> Chưa dùng, có thể lưu slug
        }

        # Insert Parent
        res = self.db.table("products").insert(product_data).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="Failed to insert product")
        new_id = res.data[0]['id']

        # 2. Insert Images
        if payload.images:
            img_data = [{"product_id": new_id, "url": url} for url in payload.images]
            self.db.table("product_images").insert(img_data).execute()

        # 3. Insert Variants (Children)
        if payload.variants:
            variations_payload = []
            for v in payload.variants:
                # Xử lý 'Dung tích' từ attributes của biến thể
                # Input: 'attributes': {'Dung tích': '30 ml'}
                capacity_val = v.attributes.get("Dung tích") if v.attributes else None
                
                # Nếu không có trong attributes thì lấy từ tên (fallback)
                if not capacity_val:
                    capacity_val = v.name # "30 ml"

                variations_payload.append({
                    "product_id": new_id,
                    
                    # Mapping giá (ép kiểu int cho chắc)
                    "origin_price": int(float(v.price)),
                    "price_after_discount": int(float(v.sale_price)) if v.sale_price else 0,
                    
                    # Mapping Stock vào cột discount (theo thỏa thuận cũ)
                    "discount": int(float(v.stock)),
                    
                    # Mapping Dung tích vào cột capacity
                    "capacity": capacity_val, 
                    
                    # Mapping Tên biến thể vào cột unit
                    "unit": v.name 
                })
            
            self.db.table("product_variations").insert(variations_payload).execute()
            
        return new_id

    async def get_product_detail(self, product_id: int):
        # Lấy data raw
        res = self.db.table("products").select(
            "*, variants:product_variations(*), images:product_images(url)"
        ).eq("id", product_id).single().execute()
        
        if not res.data:
            raise HTTPException(status_code=404, detail="Product not found")
        
        row = res.data
        style_config, general_attrs = self._deserialize_extra_data(row)

        # Map ngược DB -> Response JSON
        response = {
            "id": row["id"],
            "created_at": row["created_at"],
            "name": row["title"],
            "brand": row["brand"],
            "short_description": row["summary"],
            "description": row["full_description"],
            "base_price": row.get("base_price"),
            
            # Phục hồi từ JSON string
            "has_variants": style_config.get("has_variants", False),
            "base_sku": style_config.get("base_sku"),
            "base_stock": style_config.get("base_stock", 0),
            "variant_options": style_config.get("variant_options", []),
            "general_attributes": general_attrs,

            "images": [img["url"] for img in row.get("images", [])],
            "variants": []
        }

        # Map variants
        if row.get("variants"):
            for v in row["variants"]:
                response["variants"].append({
                    "id": v["id"],
                    "name": v["unit"],       
                    "sku": v["capacity"],     
                    "stock": v["discount"],   
                    "price": v["origin_price"],
                    "sale_price": v["price_after_discount"],
                    "attributes": {} # Không lưu trong DB, FE tự parse từ name nếu cần
                })
        
        return response

    async def update_product(self, product_id: int, payload: ProductRequest):
        # 1. Update Parent
        longevity_val = self._extract_attribute_value(payload.general_attributes, "Độ lưu hương")
        gender_val = self._extract_attribute_value(payload.general_attributes, "Giới tính")
        family_val = self._extract_attribute_value(payload.general_attributes, "Nhóm hương")
        style_val = self._extract_attribute_value(payload.general_attributes, "Phong cách")
        concentration_val = self._extract_attribute_value(payload.general_attributes, "Nồng độ")
        ingredients_json = json.dumps([a.dict() for a in payload.general_attributes], ensure_ascii=False)
        def _to_int(value):
                    if value is None or value == "":
                        return None
                    try:
                        return int(float(value))
                    except:
                        return None
        product_data = {
            "title": payload.name,
            "brand": payload.brand,
            "summary": payload.short_description,
            "full_description": payload.description,
            "longevity": longevity_val,
            "gender": gender_val,
            "fragrance_family": family_val,
            "style": style_val,
            "concentration": concentration_val,
            "ingredients": ingredients_json
        }
        self.db.table("products").update(product_data).eq("id", product_id).execute()

        # 2. Update Images (Xóa hết thêm lại cho đơn giản)
        self.db.table("product_images").delete().eq("product_id", product_id).execute()
        if payload.images:
            img_data = [{"product_id": product_id, "url": url} for url in payload.images]
            self.db.table("product_images").insert(img_data).execute()

        # 3. Sync Variants (Khó nhất)
        if not payload.has_variants:
             self.db.table("product_variations").delete().eq("product_id", product_id).execute()
        else:
            # Chiến thuật đơn giản an toàn:
            # Lấy list ID hiện có -> So sánh với list ID gửi lên
            # a. Delete những ID không còn
            incoming_ids = [v.id for v in payload.variants if v.id]
            
            current_vars = self.db.table("product_variations").select("id").eq("product_id", product_id).execute()
            current_ids = [item['id'] for item in current_vars.data]
            
            ids_to_delete = list(set(current_ids) - set(incoming_ids))
            if ids_to_delete:
                self.db.table("product_variations").delete().in_("id", ids_to_delete).execute()

            # b. Upsert (Insert or Update)
            upsert_data = []
            for v in payload.variants:
                item = {
                    "product_id": product_id,
                    "origin_price": _to_int(v.price),
                    "price_after_discount": _to_int(v.sale_price) or _to_int(v.price),
                    "discount": v.stock,
                    "capacity": v.sku,
                    "unit": v.name
                }
                if v.id:
                    item["id"] = v.id # Có ID -> Update
                
                upsert_data.append(item)
            
            if upsert_data:
                self.db.table("product_variations").upsert(upsert_data).execute()