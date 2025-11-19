import os
from typing import List
from openai import OpenAI # Nhớ cài: pip install openai

# Khởi tạo client một lần ở ngoài hàm để tránh overhead
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def generate_embedding(text: str) -> List[float]:
    """
    Tạo embedding sử dụng model text-embedding-3-large
    """
    # Validate đầu vào để tránh lỗi API
    if not text or not isinstance(text, str):
        return []

    # Xóa dòng mới để tối ưu token (OpenAI khuyên dùng)
    text = text.replace("\n", " ")

    try:
        response = client.embeddings.create(
            input=text,
            model="text-embedding-3-large",
            dimensions=3072 
        )
        
        return response.data[0].embedding
        
    except Exception as e:
        print(f"Lỗi Embedding: {e}")
        return []