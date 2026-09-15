"""Voyage AI HTTP Client for generating vector embeddings."""

import logging
from typing import List, Optional
import httpx
from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class VoyageClient:
    """Async HTTP Client for Voyage AI Embedding API."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.api_key = self.settings.voyage_api_key
        self.model = self.settings.embedding_model or "voyage-4"
        self.base_url = "https://api.voyageai.com/v1"
        self.timeout = httpx.Timeout(60.0, connect=10.0)

    async def create_embeddings(
        self,
        texts: List[str],
        input_type: Optional[str] = "document",
        truncation: bool = True,
    ) -> List[List[float]]:
        """
        Gửi batch texts lên Voyage AI để lấy danh sách vector embedding.
        
        Args:
            texts: Danh sách chuỗi văn bản cần embed.
            input_type: 'document' (khi index) hoặc 'query' (khi search).
            truncation: Tự động truncate text nếu vượt context window của model.
        """
        if not texts:
            return []

        if not self.api_key:
            if self.settings.allow_mock_embedding:
                logger.warning("VOYAGE_API_KEY is not set. Generating mock embeddings (1024 dims).")
                dim = self.settings.embedding_dimension
                return [[0.0] * dim for _ in texts]
            raise ValueError("VOYAGE_API_KEY is missing in settings and allow_mock_embedding is False.")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "input": texts,
            "model": self.model,
            "input_type": input_type,
            "truncation": truncation,
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(
                    f"{self.base_url}/embeddings",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
                
                # Sắp xếp embeddings theo đúng index trả về
                embeddings_data = data.get("data", [])
                embeddings_data.sort(key=lambda x: x.get("index", 0))
                return [item["embedding"] for item in embeddings_data]

            except httpx.HTTPStatusError as e:
                logger.error(f"Voyage AI HTTP Error {e.response.status_code}: {e.response.text}")
                raise
            except Exception as e:
                logger.error(f"Voyage AI Connection Error: {str(e)}")
                raise
