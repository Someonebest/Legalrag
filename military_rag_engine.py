# military_rag_engine.py
import numpy as np
from typing import List, Dict, Optional, Tuple, Any
from dataclasses import dataclass, field
import asyncio
import json
import logging
from datetime import datetime
import hashlib
from pathlib import Path

# Імпорт бібліотек (встановити: pip install qdrant-client sentence-transformers rank-bm25)
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse
from sentence_transformers import SentenceTransformer
from rank_bm25 import BM25Okapi
import re

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class LegalChunk:
    """Фрагмент правового документу з метаданими"""
    id: str
    text: str
    embedding: Optional[List[float]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    bm25_tokens: Optional[List[str]] = None
    
    @property
    def document_info(self) -> str:
        """Форматує інформацію про документ для відображення"""
        doc_id = self.metadata.get('doc_id', 'N/A')
        title = self.metadata.get('title', 'Без назви')
        article = self.metadata.get('article_number')
        
        info = f"[{doc_id}] {title}"
        if article:
            info += f" - Стаття {article}"
        
        return info


class MilitaryLegalChunker:
    """Спеціалізований чанкер для українських правових документів"""
    
    # Оптимальні роздільники для правових текстів
    LEGAL_SEPARATORS = [
        "\n\nРОЗДІЛ ",        # Розділ
        "\n\nГЛАВА ",         # Глава
        "\n\nСтаття ",        # Стаття
        "\n\nЧастина ",       # Частина статті
        "\n\nпункт ",         # Пункт
        "\n\n",               # Подвійний перенос
        "\. ",                # Речення
        "\n",                 # Одинарний перенос
    ]
    
    # Патерни для виявлення структури
    ARTICLE_PATTERN = r'Стаття\s+(\d+)(?:\.|\))?\s*(.*?)(?=\n\nСтаття\s+\d+|$)'
    PART_PATTERN = r'(\d+)\.\s*(.*?)(?=\n\n\d+\.|\n\nСтаття|$)'
    
    def __init__(self, chunk_size: int = 800, chunk_overlap: int = 100):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        
    def chunk_document(self, law_text: str, metadata: Dict) -> List[LegalChunk]:
        """
        Розбиває правовий документ на смислові фрагменти
        
        Args:
            law_text: Текст закону
            metadata: Метадані документу
        
        Returns:
            Список фрагментів LegalChunk
        """
        chunks = []
        
        # Спроба розбити по статтях
        articles = self._extract_articles(law_text)
        
        if articles:
            for article_num, article_text in articles.items():
                article_chunks = self._chunk_by_sentences(
                    article_text, 
                    metadata, 
                    article_num
                )
                chunks.extend(article_chunks)
        else:
            # Якщо структури не знайдено, використовуємо загальний чанкінг
            text_chunks = self._split_text_by_size(law_text)
            
            for i, chunk_text in enumerate(text_chunks):
                chunk_id = f"{metadata.get('doc_id', 'doc')}_chunk_{i}"
                
                chunk = LegalChunk(
                    id=chunk_id,
                    text=chunk_text,
                    metadata={
                        **metadata,
                        'chunk_index': i,
                        'chunk_type': 'general',
                        'total_chunks': len(text_chunks)
                    }
                )
                chunks.append(chunk)
        
        # Додаємо токени для BM25
        for chunk in chunks:
            chunk.bm25_tokens = self._tokenize_for_bm25(chunk.text)
        
        logger.info(f"Created {len(chunks)} chunks for document {metadata.get('doc_id')}")
        return chunks
    
    def _extract_articles(self, text: str) -> Dict[str, str]:
        """Витягує статті з тексту закону"""
        articles = {}
        
        # Пошук статей з різними форматами нумерації
        patterns = [
            r'Стаття\s+(\d+)\.?\s*\n?(.*?)(?=Стаття\s+\d+|$)',
            r'Стаття\s+(\d+)\)\s*\n?(.*?)(?=Стаття\s+\d+|$)',
            r'\n(\d+)\.\s*(.*?)(?=\n\d+\.|\nСтаття|$)',
        ]
        
        for pattern in patterns:
            matches = re.finditer(pattern, text, re.DOTALL | re.IGNORECASE)
            for match in matches:
                article_num = match.group(1)
                article_text = match.group(2).strip()
                
                if article_text and len(article_text) > 10:  # Мінімальна довжина
                    articles[article_num] = article_text
        
        return articles
    
    def _chunk_by_sentences(self, text: str, metadata: Dict, article_num: str) -> List[LegalChunk]:
        """Розбиває текст статті на фрагменти за реченнями"""
        # Розділяємо на речення
        sentences = re.split(r'(?<=[.!?])\s+', text)
        
        chunks = []
        current_chunk = []
        current_length = 0
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            sentence_length = len(sentence)
            
            # Якщо додавання речення перевищить розмір чанку
            if current_length + sentence_length > self.chunk_size and current_chunk:
                # Зберігаємо поточний чанк
                chunk_text = ' '.join(current_chunk)
                chunk_id = f"{metadata.get('doc_id', 'doc')}_art{article_num}_chunk{len(chunks)}"
                
                chunk = LegalChunk(
                    id=chunk_id,
                    text=chunk_text,
                    metadata={
                        **metadata,
                        'article_number': article_num,
                        'chunk_index': len(chunks),
                        'chunk_type': 'article'
                    }
                )
                chunks.append(chunk)
                
                # Починаємо новий чанк з оверлапом
                overlap_start = max(0, len(current_chunk) - 3)  # Останні 3 речення
                current_chunk = current_chunk[overlap_start:] + [sentence]
                current_length = len(' '.join(current_chunk))
            else:
                current_chunk.append(sentence)
                current_length += sentence_length
        
        # Додаємо останній чанк
        if current_chunk:
            chunk_text = ' '.join(current_chunk)
            chunk_id = f"{metadata.get('doc_id', 'doc')}_art{article_num}_chunk{len(chunks)}"
            
            chunk = LegalChunk(
                id=chunk_id,
                text=chunk_text,
                metadata={
                    **metadata,
                    'article_number': article_num,
                    'chunk_index': len(chunks),
                    'chunk_type': 'article'
                }
            )
            chunks.append(chunk)
        
        return chunks
    
    def _split_text_by_size(self, text: str) -> List[str]:
        """Розбиває текст на фрагменти фіксованого розміру"""
        words = text.split()
        chunks = []
        current_chunk = []
        current_length = 0
        
        for word in words:
            word_length = len(word) + 1  # +1 для пробілу
            
            if current_length + word_length > self.chunk_size and current_chunk:
                chunks.append(' '.join(current_chunk))
                
                # Оверлап: зберігаємо останні 50 слів
                overlap_words = 50
                current_chunk = current_chunk[-overlap_words:] if len(current_chunk) > overlap_words else current_chunk
                current_chunk.append(word)
                current_length = len(' '.join(current_chunk))
            else:
                current_chunk.append(word)
                current_length += word_length
        
        if current_chunk:
            chunks.append(' '.join(current_chunk))
        
        return chunks
    
    def _tokenize_for_bm25(self, text: str) -> List[str]:
        """Токенізація тексту для BM25"""
        # Прибираємо пунктуацію, переводимо в нижній регістр
        text = re.sub(r'[^\w\s]', ' ', text.lower())
        # Розбиваємо на слова, прибираємо короткі слова
        tokens = [token for token in text.split() if len(token) > 2]
        return tokens


class MilitaryRAGEngine:
    """Гібридний RAG двигун для українського військового законодавства"""
    
    def __init__(
        self,
        qdrant_host: str = "localhost",
        qdrant_port: int = 6333,
        collection_name: str = "ukrainian_military_laws",
        embedding_model_name: str = "intfloat/multilingual-e5-large"
    ):
        # Qdrant клієнт
        self.qdrant = QdrantClient(
            host=qdrant_host,
            port=qdrant_port,
            timeout=30
        )
        
        self.collection_name = collection_name
        
        # Завантаження моделі для ембеддінгів
        logger.info(f"Loading embedding model: {embedding_model_name}")
        self.embedding_model = SentenceTransformer(embedding_model_name)
        
        # BM25 індекс
        self.bm25_corpus = []
        self.bm25_chunks = []
        self.bm25_index = None
        
        # Чанкер
        self.chunker = MilitaryLegalChunker()
        
        # Ініціалізація колекції
        self._init_collection()
        
        logger.info("Military RAG Engine initialized")
    
    def _init_collection(self):
        """Ініціалізація Qdrant колекції"""
        try:
            collections = self.qdrant.get_collections()
            collection_names = [c.name for c in collections.collections]
            
            if self.collection_name not in collection_names:
                # Створюємо нову колекцію
                vector_size = self.embedding_model.get_sentence_embedding_dimension()
                
                self.qdrant.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=models.VectorParams(
                        size=vector_size,
                        distance=models.Distance.COSINE
                    )
                )
                logger.info(f"Created collection: {self.collection_name}")
            else:
                logger.info(f"Collection exists: {self.collection_name}")
                
        except Exception as e:
            logger.error(f"Failed to initialize collection: {e}")
            raise
    
    def index_document(self, law_text: str, metadata: Dict) -> int:
        """
        Індексує документ у векторній БД та BM25
        
        Args:
            law_text: Текст закону
            metadata: Метадані документу
        
        Returns:
            Кількість індексованих фрагментів
        """
        # Розбиваємо документ на фрагменти
        chunks = self.chunker.chunk_document(law_text, metadata)
        
        if not chunks:
            logger.warning(f"No chunks created for document: {metadata.get('doc_id')}")
            return 0
        
        # Генеруємо ембеддінги
        logger.info(f"Generating embeddings for {len(chunks)} chunks...")
        
        points = []
        for i, chunk in enumerate(chunks):
            try:
                # Для E5 моделі потрібен префікс
                text_for_embedding = f"passage: {chunk.text}"
                embedding = self.embedding_model.encode(text_for_embedding)
                chunk.embedding = embedding.tolist()
                
                # Створюємо точку для Qdrant
                point = models.PointStruct(
                    id=self._generate_point_id(chunk.id),
                    vector=chunk.embedding,
                    payload={
                        'text': chunk.text,
                        'chunk_id': chunk.id,
                        **chunk.metadata
                    }
                )
                points.append(point)
                
                # Додаємо до BM25 корпусу
                self.bm25_corpus.append(chunk.bm25_tokens)
                self.bm25_chunks.append(chunk)
                
            except Exception as e:
                logger.error(f"Failed to process chunk {i}: {e}")
        
        # Індексуємо в Qdrant
        if points:
            try:
                self.qdrant.upsert(
                    collection_name=self.collection_name,
                    points=points,
                    wait=True
                )
                logger.info(f"Indexed {len(points)} chunks in Qdrant")
            except Exception as e:
                logger.error(f"Failed to index in Qdrant: {e}")
        
        # Оновлюємо BM25 індекс
        if self.bm25_corpus:
            self.bm25_index = BM25Okapi(self.bm25_corpus)
            logger.info(f"BM25 index updated with {len(self.bm25_corpus)} chunks")
        
        return len(points)
    
    def hybrid_search(
        self,
        query: str,
        top_k: int = 5,
        bm25_weight: float = 0.4,
        vector_weight: float = 0.6,
        filters: Optional[Dict] = None
    ) -> List[Dict]:
        """
        Гібридний пошук з використанням BM25 та векторного пошуку
        
        Args:
            query: Пошуковий запит
            top_k: Кількість результатів
            bm25_weight: Вага BM25 (0-1)
            vector_weight: Вага векторного пошуку (0-1)
            filters: Фільтри за метаданими
        
        Returns:
            Список результатів з ранжуванням
        """
        results = []
        
        # 1. Векторний пошук
        vector_results = self._vector_search(query, top_k * 2, filters)
        
        # 2. BM25 пошук
        bm25_results = self._bm25_search(query, top_k * 2)
        
        # 3. Fusion з Reciprocal Rank Fusion (RRF)
        fused_results = self._fuse_results(
            vector_results, 
            bm25_results, 
            bm25_weight, 
            vector_weight
        )
        
        # 4. Повертаємо топ-K результатів
        sorted_results = sorted(fused_results.items(), key=lambda x: x[1]['score'], reverse=True)
        
        for chunk_id, result_data in sorted_results[:top_k]:
            results.append({
                'chunk': result_data['chunk'],
                'score': result_data['score'],
                'vector_rank': result_data.get('vector_rank', 999),
                'bm25_rank': result_data.get('bm25_rank', 999),
                'fusion_method': 'RRF'
            })
        
        return results
    
    def _vector_search(self, query: str, top_k: int, filters: Optional[Dict] = None) -> List[Tuple[str, float, int]]:
        """Векторний пошук через Qdrant"""
        # Генеруємо ембеддінг для запиту
        query_for_embedding = f"query: {query}"
        query_embedding = self.embedding_model.encode(query_for_embedding).tolist()
        
        # Створюємо фільтр для Qdrant
        qdrant_filter = None
        if filters:
            filter_conditions = []
            
            for key, value in filters.items():
                if isinstance(value, list):
                    # Для списку значень використовуємо match_any
                    condition = models.FieldCondition(
                        key=key,
                        match=models.MatchAny(any=value)
                    )
                else:
                    # Для одиночного значення
                    condition = models.FieldCondition(
                        key=key,
                        match=models.MatchValue(value=value)
                    )
                filter_conditions.append(condition)
            
            qdrant_filter = models.Filter(must=filter_conditions)
        
        # Виконуємо пошук
        try:
            search_results = self.qdrant.search(
                collection_name=self.collection_name,
                query_vector=query_embedding,
                query_filter=qdrant_filter,
                limit=top_k,
                with_payload=True,
                with_vectors=False
            )
            
            # Форматуємо результати
            results = []
            for rank, hit in enumerate(search_results):
                chunk_id = hit.payload.get('chunk_id', '')
                chunk_text = hit.payload.get('text', '')
                metadata = {k: v for k, v in hit.payload.items() if k not in ['text', 'chunk_id']}
                
                chunk = LegalChunk(
                    id=chunk_id,
                    text=chunk_text,
                    metadata=metadata
                )
                
                results.append((chunk_id, hit.score, rank, chunk))
            
            return results
            
        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            return []
    
    def _bm25_search(self, query: str, top_k: int) -> List[Tuple[str, float, int]]:
        """BM25 пошук"""
        if not self.bm25_index:
            return []
        
        # Токенізація запиту
        query_tokens = self.chunker._tokenize_for_bm25(query)
        
        if not query_tokens:
            return []
        
        # Отримуємо бали
        scores = self.bm25_index.get_scores(query_tokens)
        
        # Сортуємо за балами
        top_indices = np.argsort(scores)[::-1][:top_k]
        
        results = []
        for rank, idx in enumerate(top_indices):
            if idx < len(self.bm25_chunks):
                chunk = self.bm25_chunks[idx]
                score = scores[idx]
                results.append((chunk.id, score, rank, chunk))
        
        return results
    
    def _fuse_results(
        self, 
        vector_results: List[Tuple[str, float, int, LegalChunk]],
        bm25_results: List[Tuple[str, float, int, LegalChunk]],
        bm25_weight: float,
        vector_weight: float
    ) -> Dict[str, Dict]:
        """Обєднує результати за допомогою RRF"""
        fused = {}
        
        # Константа для RRF
        k = 60
        
        # Обробляємо векторні результати
        for chunk_id, score, rank, chunk in vector_results:
            if chunk_id not in fused:
                fused[chunk_id] = {
                    'chunk': chunk,
                    'score': 0.0,
                    'vector_rank': rank,
                    'bm25_rank': 999
                }
            
            # Додаємо RRF score для векторного пошуку
            rrf_score = vector_weight * (1.0 / (k + rank + 1))
            fused[chunk_id]['score'] += rrf_score
        
        # Обробляємо BM25 результати
        for chunk_id, score, rank, chunk in bm25_results:
            if chunk_id not in fused:
                fused[chunk_id] = {
                    'chunk': chunk,
                    'score': 0.0,
                    'vector_rank': 999,
                    'bm25_rank': rank
                }
            else:
                fused[chunk_id]['bm25_rank'] = rank
            
            # Додаємо RRF score для BM25
            rrf_score = bm25_weight * (1.0 / (k + rank + 1))
            fused[chunk_id]['score'] += rrf_score
        
        return fused
    
    def _generate_point_id(self, chunk_id: str) -> str:
        """Генерує унікальний ID для точки"""
        # Використовуємо хеш для унікальності
        return hashlib.md5(chunk_id.encode()).hexdigest()
    
    def get_collection_stats(self) -> Dict:
        """Отримує статистику колекції"""
        try:
            info = self.qdrant.get_collection(self.collection_name)
            return {
                'vectors_count': info.points_count,
                'status': info.status,
                'collection_name': self.collection_name
            }
        except Exception as e:
            logger.error(f"Failed to get collection stats: {e}")
            return {}


# Приклад використання
async def demo_military_rag():
    """Демонстрація роботи військового RAG двигуна"""
    
    print("=== Ініціалізація Military RAG Engine ===")
    
    # Ініціалізуємо двигун
    rag_engine = MilitaryRAGEngine(
        qdrant_host="localhost",
        qdrant_port=6333,
        collection_name="ukr_military_laws_v1"
    )
    
    # Статистика колекції
    stats = rag_engine.get_collection_stats()
    print(f"Колекція: {stats.get('collection_name')}")
    print(f"Кількість векторів: {stats.get('vectors_count', 0)}")
    
    # Завантажуємо тестовий документ
    print("\n=== Тестовий документ ===")
    
    test_law_text = """
    Статут внутрішньої служби Збройних Сил України
    
    РОЗДІЛ 1. ЗАГАЛЬНІ ПОЛОЖЕННЯ
    
    Стаття 1. Визначення та завдання
    1. Статут внутрішньої служби Збройних Сил України визначає порядок організації та несення внутрішньої служби.
    2. Внутрішня служба має забезпечувати підтримання встановленого порядку та безпеки.
    
    Стаття 2. Обов'язки військовослужбовців
    1. Військовослужбовці зобов'язані знати та неухильно виконувати вимоги Статуту.
    2. Порушення вимог Статуту тягне за собою дисциплінарну відповідальність.
    
    Стаття 3. Дисциплінарна практика
    1. Командири повинні проводити регулярну роботу з підтримання дисципліни.
    2. Порушення виявляються та документуються у встановленому порядку.
    """
    
    test_metadata = {
        'doc_id': '548-XIV',
        'title': 'Статут внутрішньої служби ЗСУ',
        'status': 'чинний',
        'revision_date': '15.03.2023',
        'law_type': 'статут',
        'priority': 1
    }
    
    # Індексуємо документ
    print("Індексація тестового документа...")
    chunks_indexed = rag_engine.index_document(test_law_text, test_metadata)
    print(f"Індексовано фрагментів: {chunks_indexed}")
    
    # Тестові запити
    test_queries = [
        "Що визначає Статут внутрішньої служби?",
        "Які обов'язки військовослужбовців?",
        "Дисциплінарна відповідальність за порушення",
    ]
    
    for query in test_queries:
        print(f"\n=== Пошук: '{query}' ===")
        
        results = rag_engine.hybrid_search(
            query=query,
            top_k=3,
            bm25_weight=0.4,
            vector_weight=0.6
        )
        
        print(f"Знайдено результатів: {len(results)}")
        
        for i, result in enumerate(results):
            chunk = result['chunk']
            print(f"\n{i+1}. {chunk.document_info}")
            print(f"   Score: {result['score']:.4f}")
            print(f"   Текст: {chunk.text[:150]}...")
    
    # Отримуємо оновлену статистику
    stats = rag_engine.get_collection_stats()
    print(f"\n=== Фінальна статистика ===")
    print(f"Всього векторів у колекції: {stats.get('vectors_count', 0)}")
    print(f"Розмір BM25 корпусу: {len(rag_engine.bm25_corpus)}")
    
    return rag_engine


if __name__ == "__main__":
    # Запуск демонстрації
    rag = asyncio.run(demo_military_rag())