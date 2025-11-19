from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, field_validator, Field
from datetime import datetime

# --- Shared Objects ---
class Attribute(BaseModel):
    name: str
    value: str

class VariantOption(BaseModel):
    name: str
    values: List[str]

class VariantItem(BaseModel):
    id: Optional[int] = None # Có ID là update, không có là create
    name: str
    sku: str
    price: float
    sale_price: Optional[float] = None
    stock: int = 0
    image: Optional[str] = None
    attributes: Optional[Dict[str, Any]] = {}
    @field_validator('price', 'sale_price', mode='before')
    def parse_int_fields(cls, v):
        """
        Chuyển đổi mọi thể loại số (string float, float, string int) về int chuẩn
        Ví dụ: "2200000.0" -> 2200000
               2200000.0  -> 2200000
               ""         -> 0 (hoặc None tùy logic)
        """
        if v is None or v == "":
            return 0 # Hoặc return None tùy bạn
        try:
            # float(v) xử lý được cả chuỗi "200.0" lẫn số 200.0
            return int(float(v))
        except ValueError:
            return 0
# --- Input Schema (Create/Update) ---
class ProductRequest(BaseModel):
    name: str
    brand: Optional[str] = None
    short_description: Optional[str] = None
    description: Optional[str] = None
    has_variants: bool = False
    
    # Simple Product Data
    base_price: Optional[float] = 0
    base_stock: Optional[int] = 0
    base_sku: Optional[str] = None
    @field_validator('base_price', mode='before')
    def parse_int_fields(cls, v):
        """
        Chuyển đổi mọi thể loại số (string float, float, string int) về int chuẩn
        Ví dụ: "2200000.0" -> 2200000
               2200000.0  -> 2200000
               ""         -> 0 (hoặc None tùy logic)
        """
        if v is None or v == "":
            return 0 # Hoặc return None tùy bạn
        try:
            # float(v) xử lý được cả chuỗi "200.0" lẫn số 200.0
            return int(float(v))
        except ValueError:
            return 0
    # Metadata
    general_attributes: List[Attribute] = [] # Tech specs
    variant_options: List[VariantOption] = [] # Config variants
    
    # Relations
    variants: List[VariantItem] = []
    images: List[str] = []

# --- Output Schema (Response) ---
class ProductResponse(ProductRequest):
    id: int
    created_at: Union[datetime, str]
    variants_count: int = 0
    thumbnail: Optional[str] = None