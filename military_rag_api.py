# military_rag_api.py
from fastapi import FastAPI, HTTPException, Depends, Security, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
import uvicorn
import jwt
import datetime
from datetime import timedelta
import logging
import asyncio
from contextlib import asynccontextmanager

from military_rag_engine import MilitaryRAGEngine, LegalChunk
from rada_parser_enhanced import SyncRadaScraper, UkrainianLaw

# Налаштування логування
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Моделі запитів/відповідей
class SearchRequest(BaseModel):
    query: str = Field(..., description="Пошуковий запит")
    top_k: int = Field(5, ge=1, le=20, description="Кількість результатів")
    filters: Optional[Dict[str, Any]] = Field(None, description="Фільтри за метаданими")
    use_hybrid: bool = Field(True, description="Використовувати гібридний пошук")
    bm25_weight: float = Field(0.4, ge=0.0, le=1.0, description="Вага BM25")
    vector_weight: float = Field(0.6, ge=0.0, le=1.0, description="Вага векторного пошуку")

class SearchResult(BaseModel):
    rank: int
    score: float
    text: str
    metadata: Dict[str, Any]
    document_info: str
    chunk_id: str

class SearchResponse(BaseModel):
    query: str
    results: List[SearchResult]
    total_results: int
    search_time_ms: float

class IndexRequest(BaseModel):
    doc_id: str = Field(..., description="ID документа на rada.gov.ua")
    force_refresh: bool = Field(False, description="Примусове оновлення")

class IndexResponse(BaseModel):
    doc_id: str
    title: str
    chunks_indexed: int
    status: str
    processing_time_ms: float

class HealthResponse(BaseModel):
    status: str
    qdrant_connected: bool
    collection_stats: Dict[str, Any]
    total_chunks: int
    uptime_seconds: float

# JWT налаштування
SECRET_KEY = "your-secret-key-change-in-production"  # Змініть на реальний секретний ключ
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15

security = HTTPBearer()
app_start_time = datetime.datetime.now()

# Глобальні об'єкти
rag_engine = None
rada_scraper = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Життєвий цикл додатку"""
    global rag_engine, rada_scraper
    
    # Ініціалізація при запуску
    logger.info("Initializing Military RAG System...")
    
    # Ініціалізуємо RAG двигун
    try:
        rag_engine = MilitaryRAGEngine(
            qdrant_host="localhost",
            qdrant_port=6333,
            collection_name="ukr_military_laws_prod"
        )
        logger.info("RAG Engine initialized")
    except Exception as e:
        logger.error(f"Failed to initialize RAG Engine: {e}")
        raise
    
    # Ініціалізуємо парсер
    rada_scraper = SyncRadaScraper(cache_dir="./cache/rada_docs")
    logger.info("Rada Scraper initialized")
    
    yield
    
    # Очищення при завершенні
    logger.info("Shutting down Military RAG System...")
    if rag_engine:
        # Можна додати очищення ресурсів
        pass

# Створюємо FastAPI додаток
app = FastAPI(
    title="Military RAG System API",
    description="API для системи аналізу військового законодавства України",
    version="1.0.0",
    lifespan=lifespan
)

# Додаємо CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Обмежте в продакшені!
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Утиліти для автентифікації
def verify_token(credentials: HTTPAuthorizationCredentials = Security(security)):
    """Перевірка JWT токена"""
    token = credentials.credentials
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )

def create_access_token(data: dict):
    """Створення JWT токена"""
    to_encode = data.copy()
    expire = datetime.datetime.now(datetime.timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

# Кінцеві точки API
@app.get("/", tags=["Root"])
async def root():
    """Коренева кінцева точка"""
    return {
        "service": "Military RAG System",
        "version": "1.0.0",
        "status": "operational",
        "description": "Система аналізу військового законодавства України"
    }

@app.get("/health", response_model=HealthResponse, tags=["Monitoring"])
async def health_check():
    """Перевірка стану системи"""
    global rag_engine
    
    if not rag_engine:
        raise HTTPException(status_code=503, detail="RAG Engine not initialized")
    
    try:
        # Статистика колекції
        stats = rag_engine.get_collection_stats()
        
        # Перевірка з'єднання з Qdrant
        qdrant_connected = stats.get('status') == 'green'
        
        # Загальна кількість фрагментів
        total_chunks = len(rag_engine.bm25_corpus) if rag_engine.bm25_corpus else 0
        
        # Uptime
        uptime = (datetime.datetime.now() - app_start_time).total_seconds()
        
        return HealthResponse(
            status="healthy" if qdrant_connected else "degraded",
            qdrant_connected=qdrant_connected,
            collection_stats=stats,
            total_chunks=total_chunks,
            uptime_seconds=uptime
        )
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(status_code=503, detail=f"Health check failed: {str(e)}")

@app.post("/auth/login", tags=["Authentication"])
async def login(username: str, password: str):
    """Отримання JWT токена"""
    # Тут має бути реальна перевірка користувача
    if username == "admin" and password == "military_rag_2024":
        access_token = create_access_token(data={"sub": username, "role": "admin"})
        return {"access_token": access_token, "token_type": "bearer"}
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

@app.post("/search", response_model=SearchResponse, tags=["Search"])
async def search_documents(
    request: SearchRequest,
    token_payload: dict = Depends(verify_token)
):
    """Пошук у законодавчій базі"""
    global rag_engine
    
    if not rag_engine:
        raise HTTPException(status_code=503, detail="RAG Engine not initialized")
    
    start_time = datetime.datetime.now()
    
    try:
        # Виконуємо пошук
        if request.use_hybrid:
            raw_results = rag_engine.hybrid_search(
                query=request.query,
                top_k=request.top_k,
                bm25_weight=request.bm25_weight,
                vector_weight=request.vector_weight,
                filters=request.filters
            )
        else:
            # Тільки векторний пошук
            raw_results = rag_engine._vector_search(
                query=request.query,
                top_k=request.top_k,
                filters=request.filters
            )
        
        # Форматуємо результати
        formatted_results = []
        for i, result in enumerate(raw_results):
            if isinstance(result, dict):
                # Гібридний результат
                chunk = result['chunk']
                score = result['score']
                chunk_id = chunk.id
            else:
                # Векторний результат
                chunk_id, score, rank, chunk = result
                chunk_id = chunk_id
            
            formatted_results.append(SearchResult(
                rank=i + 1,
                score=score,
                text=chunk.text,
                metadata=chunk.metadata,
                document_info=chunk.document_info,
                chunk_id=chunk_id
            ))
        
        # Час виконання
        end_time = datetime.datetime.now()
        search_time_ms = (end_time - start_time).total_seconds() * 1000
        
        logger.info(f"Search completed: '{request.query}' - {len(formatted_results)} results in {search_time_ms:.2f}ms")
        
        return SearchResponse(
            query=request.query,
            results=formatted_results,
            total_results=len(formatted_results),
            search_time_ms=search_time_ms
        )
        
    except Exception as e:
        logger.error(f"Search failed: {e}")
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")

@app.post("/index/{doc_id}", response_model=IndexResponse, tags=["Indexing"])
async def index_document(
    doc_id: str,
    request: IndexRequest = None,
    token_payload: dict = Depends(verify_token)
):
    """Індексація нового документа"""
    global rag_engine, rada_scraper
    
    if not rag_engine or not rada_scraper:
        raise HTTPException(status_code=503, detail="System not fully initialized")
    
    start_time = datetime.datetime.now()
    
    try:
        # Отримуємо документ
        law = rada_scraper.fetch_document_sync(doc_id)
        
        if not law:
            raise HTTPException(status_code=404, detail=f"Document {doc_id} not found")
        
        # Перевіряємо, чи документ ще чинний
        if law.status != "чинний":
            logger.warning(f"Document {doc_id} is not active: {law.status}")
        
        # Підготуємо метадані
        metadata = {
            'doc_id': law.doc_id,
            'title': law.title,
            'status': law.status,
            'revision_date': law.revision_date,
            'adoption_date': law.adoption_date,
            'law_type': law.law_type,
            'priority': law.priority,
            'cross_references': law.cross_references,
            'content_hash': law.content_hash,
            'fetched_at': law.fetched_at
        }
        
        # Індексуємо документ
        chunks_indexed = rag_engine.index_document(law.text, metadata)
        
        # Час виконання
        end_time = datetime.datetime.now()
        processing_time_ms = (end_time - start_time).total_seconds() * 1000
        
        logger.info(f"Document indexed: {doc_id} - {chunks_indexed} chunks in {processing_time_ms:.2f}ms")
        
        return IndexResponse(
            doc_id=doc_id,
            title=law.title,
            chunks_indexed=chunks_indexed,
            status="success",
            processing_time_ms=processing_time_ms
        )
        
    except Exception as e:
        logger.error(f"Indexing failed for {doc_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Indexing failed: {str(e)}")

@app.post("/index/priority", tags=["Indexing"])
async def index_priority_documents(token_payload: dict = Depends(verify_token)):
    """Індексація всіх пріоритетних документів"""
    global rag_engine, rada_scraper
    
    if not rag_engine or not rada_scraper:
        raise HTTPException(status_code=503, detail="System not fully initialized")
    
    try:
        # Отримуємо пріоритетні документи
        laws = rada_scraper.fetch_priority_documents_sync()
        
        results = []
        total_chunks = 0
        
        for law in laws:
            try:
                # Підготуємо метадані
                metadata = {
                    'doc_id': law.doc_id,
                    'title': law.title,
                    'status': law.status,
                    'revision_date': law.revision_date,
                    'adoption_date': law.adoption_date,
                    'law_type': law.law_type,
                    'priority': law.priority,
                    'cross_references': law.cross_references,
                    'content_hash': law.content_hash,
                    'fetched_at': law.fetched_at
                }
                
                # Індексуємо документ
                chunks_indexed = rag_engine.index_document(law.text, metadata)
                
                results.append({
                    'doc_id': law.doc_id,
                    'title': law.title,
                    'chunks_indexed': chunks_indexed,
                    'status': 'success'
                })
                
                total_chunks += chunks_indexed
                
                logger.info(f"Indexed priority document: {law.doc_id} - {chunks_indexed} chunks")
                
                # Невелика затримка між документами
                await asyncio.sleep(0.5)
                
            except Exception as e:
                logger.error(f"Failed to index {law.doc_id}: {e}")
                results.append({
                    'doc_id': law.doc_id,
                    'title': law.title,
                    'chunks_indexed': 0,
                    'status': 'failed',
                    'error': str(e)
                })
        
        return {
            'total_documents': len(results),
            'successful': sum(1 for r in results if r['status'] == 'success'),
            'failed': sum(1 for r in results if r['status'] == 'failed'),
            'total_chunks': total_chunks,
            'results': results
        }
        
    except Exception as e:
        logger.error(f"Priority indexing failed: {e}")
        raise HTTPException(status_code=500, detail=f"Priority indexing failed: {str(e)}")

@app.get("/stats", tags=["Monitoring"])
async def get_system_stats(token_payload: dict = Depends(verify_token)):
    """Отримання статистики системи"""
    global rag_engine
    
    if not rag_engine:
        raise HTTPException(status_code=503, detail="RAG Engine not initialized")
    
    try:
        # Статистика Qdrant
        collection_stats = rag_engine.get_collection_stats()
        
        # Статистика BM25
        bm25_stats = {
            'corpus_size': len(rag_engine.bm25_corpus) if rag_engine.bm25_corpus else 0,
            'index_initialized': rag_engine.bm25_index is not None
        }
        
        # Загальна статистика
        uptime = (datetime.datetime.now() - app_start_time).total_seconds()
        
        return {
            'system': {
                'uptime_seconds': uptime,
                'start_time': app_start_time.isoformat(),
                'status': 'operational'
            },
            'qdrant': collection_stats,
            'bm25': bm25_stats,
            'engine': {
                'chunker_type': 'MilitaryLegalChunker',
                'embedding_model': 'multilingual-e5-large'
            }
        }
        
    except Exception as e:
        logger.error(f"Failed to get stats: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get stats: {str(e)}")

@app.get("/documents", tags=["Documents"])
async def list_indexed_documents(
    limit: int = 20,
    offset: int = 0,
    token_payload: dict = Depends(verify_token)
):
    """Список індексованих документів"""
    # Це спрощена реалізація - в реальній системі потрібно зберігати метадані документів окремо
    return {
        "message": "This endpoint would return list of indexed documents",
        "implementation_note": "Requires separate document metadata storage"
    }

# Обробник помилок
@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.detail,
            "status_code": exc.status_code
        }
    )

@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": str(exc)
        }
    )

# Запуск сервера
if __name__ == "__main__":
    print("=== Запуск Military RAG System API ===")
    print("Документація: http://localhost:8000/docs")
    print("")
    
    uvicorn.run(
        "military_rag_api:app",
        host="127.0.0.1",  # Тільки локальний доступ - для продакшену налаштуйте nginx
        port=8000,
        reload=True,  # Автоматичне перезавантаження для розробки
        log_level="info"
    )