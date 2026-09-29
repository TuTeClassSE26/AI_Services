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

        max_retries = 5
        base_delay = 20.0  # Safe delay for 3 RPM free tier

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for attempt in range(max_retries + 1):
                try:
                    response = await client.post(
                        f"{self.base_url}/embeddings",
                        headers=headers,
                        json=payload,
                    )
                    
                    if response.status_code == 429:
                        if attempt < max_retries:
                            # Check Retry-After header or use exponential backoff
                            retry_after = response.headers.get("Retry-After")
                            wait_time = float(retry_after) if retry_after else (base_delay * (1.5 ** attempt))
                            logger.warning(
                                "Voyage AI 429 Rate Limit hit. Waiting %.1fs before retry (%d/%d)...",
                                wait_time,
                                attempt + 1,
                                max_retries,
                            )
                            import asyncio
                            await asyncio.sleep(wait_time)
                            continue
                    
                    response.raise_for_status()
                    data = response.json()
                    
                    # Sắp xếp embeddings theo đúng index trả về
                    embeddings_data = data.get("data", [])
                    embeddings_data.sort(key=lambda x: x.get("index", 0))
                    return [item["embedding"] for item in embeddings_data]

                except httpx.HTTPStatusError as e:
                    if e.response.status_code == 429 and attempt < max_retries:
                        continue
                    logger.error(f"Voyage AI HTTP Error {e.response.status_code}: {e.response.text}")
                    raise
                except Exception as e:
                    if attempt < max_retries and isinstance(e, (httpx.ConnectError, httpx.TimeoutException)):
                        logger.warning("Voyage AI connection issue (%s). Retrying in 5s...", e)
                        import asyncio
                        await asyncio.sleep(5.0)
                        continue
                    logger.error(f"Voyage AI Connection Error: {str(e)}")
                    raise

            raise RuntimeError("Voyage AI embedding generation failed after all retry attempts.")
