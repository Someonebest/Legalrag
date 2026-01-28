# rada_parser_enhanced.py
import httpx
import asyncio
import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, List, Set
from dataclasses import dataclass, asdict
from bs4 import BeautifulSoup
import aiofiles
import logging
from urllib.parse import urljoin

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@dataclass
class UkrainianLaw:
    """Структура для зберігання інформації про український закон"""
    doc_id: str
    title: str
    text: str
    revision_date: Optional[str]
    status: str
    law_type: str
    adoption_date: Optional[str]
    cross_references: List[str]
    content_hash: str
    fetched_at: str
    priority: int = 3  # 1-вищий, 3-нижчий
    
    @classmethod
    def from_html(cls, html: str, doc_id: str) -> 'UkrainianLaw':
        """Створює об'єкт закону з HTML"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Заголовок документа
        title_elem = soup.find('h1', class_='document-title')
        title = title_elem.get_text(strip=True) if title_elem else f"Закон {doc_id}"
        
        # Основний текст
        content_div = soup.find('div', {'id': 'document'}) or soup.find('div', class_='text')
        if not content_div:
            content_div = soup.find('body')
        
        text = content_div.get_text(separator='\n', strip=True) if content_div else ""
        
        # Видалення зайвих пробілів та переносів
        text = re.sub(r'\n{3,}', '\n\n', text)
        
        # Дата редакції
        revision_date = None
        date_match = re.search(r'Редакція від (\d{2}\.\d{2}\.\d{4})', html)
        if date_match:
            revision_date = date_match.group(1)
        
        # Статус документа
        status = "чинний"
        if "втратив чинність" in html.lower() or "не чинний" in html.lower():
            status = "втратив чинність"
        elif "набрав чинності" in html.lower():
            status = "набрав чинності"
        
        # Тип документа
        law_type = "закон"
        if "наказ" in title.lower():
            law_type = "наказ"
        elif "постанова" in title.lower():
            law_type = "постанова"
        elif "статут" in title.lower():
            law_type = "статут"
        elif "інструкція" in title.lower():
            law_type = "інструкція"
        
        # Дата прийняття
        adoption_date = None
        adoption_match = re.search(r'Прийняття від (\d{2}\.\d{2}\.\d{4})', html)
        if adoption_match:
            adoption_date = adoption_match.group(1)
        
        # Перехресні посилання
        cross_refs = set()
        for link in soup.find_all('a', href=True):
            href = link['href']
            if '/laws/show/' in href:
                # Витягуємо ID документа з посилання
                ref_match = re.search(r'/laws/show/([^/]+)', href)
                if ref_match:
                    cross_refs.add(ref_match.group(1))
        
        # Генерація хешу для відстеження змін
        content_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()
        
        return cls(
            doc_id=doc_id,
            title=title,
            text=text,
            revision_date=revision_date,
            status=status,
            law_type=law_type,
            adoption_date=adoption_date,
            cross_references=list(cross_refs),
            content_hash=content_hash,
            fetched_at=datetime.utcnow().isoformat()
        )


class RadaLegislationScraper:
    """Покращений парсер для zakon.rada.gov.ua з кешуванням та обробкою помилок"""
    
    BASE_URL = "https://zakon.rada.gov.ua"
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'uk-UA,uk;q=0.9,en;q=0.8',
        'Accept-Encoding': 'gzip, deflate',
        'Connection': 'keep-alive',
    }
    
    # Пріоритетні документи для військових службових розслідувань
    PRIORITY_DOCUMENTS = {
        '548-XIV': {
            'title': 'Статут внутрішньої служби Збройних Сил України',
            'priority': 1
        },
        '551-XIV': {
            'title': 'Дисциплінарний статут Збройних Сил України',
            'priority': 1
        },
        '550-XIV': {
            'title': 'Статут гарнізонної та вартової служб Збройних Сил України',
            'priority': 1
        },
        '549-XIV': {
            'title': 'Стройовий статут Збройних Сил України',
            'priority': 1
        },
        '2232-XII': {
            'title': 'Закон України "Про військовий обов\'язок і військову службу"',
            'priority': 2
        },
        '1934-XII': {
            'title': 'Закон України "Про Збройні Сили України"',
            'priority': 2
        }
    }
    
    def __init__(self, cache_dir: str = "./cache/rada_docs"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        
        # Налаштування HTTP-клієнта
        limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)
        timeout = httpx.Timeout(30.0, connect=10.0)
        
        self.client = httpx.AsyncClient(
            headers=self.HEADERS,
            limits=limits,
            timeout=timeout,
            follow_redirects=True
        )
        
        # Словник для відстеження останніх запитів
        self.request_timestamps = []
        self.rate_limit = 1.0  # секунд між запитами
        
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.client.aclose()
    
    def _get_cache_path(self, doc_id: str) -> Path:
        """Шлях до кешованого документа"""
        safe_id = doc_id.replace('/', '_').replace('\\', '_')
        return self.cache_dir / f"{safe_id}.json"
    
    async def _rate_limit(self):
        """Обмеження частоти запитів"""
        now = datetime.now()
        
        # Видаляємо старі запити
        self.request_timestamps = [
            ts for ts in self.request_timestamps 
            if now - ts < timedelta(seconds=60)
        ]
        
        if len(self.request_timestamps) >= 30:  # Не більше 30 запитів за хвилину
            wait_time = 5.0
            logger.warning(f"Rate limit reached, waiting {wait_time} seconds")
            await asyncio.sleep(wait_time)
            self.request_timestamps.clear()
        
        # Додаємо затримку між запитами
        if self.request_timestamps:
            last_request = self.request_timestamps[-1]
            elapsed = (now - last_request).total_seconds()
            if elapsed < self.rate_limit:
                await asyncio.sleep(self.rate_limit - elapsed)
        
        self.request_timestamps.append(now)
    
    async def fetch_document(self, doc_id: str, force_refresh: bool = False) -> Optional[UkrainianLaw]:
        """
        Завантажує документ з rada.gov.ua або з кешу
        
        Args:
            doc_id: Ідентифікатор документа (наприклад, '548-XIV')
            force_refresh: Примусове оновлення кешу
        
        Returns:
            UkrainianLaw object або None якщо не вдалося
        """
        cache_path = self._get_cache_path(doc_id)
        
        # Перевірка кешу
        if not force_refresh and cache_path.exists():
            try:
                async with aiofiles.open(cache_path, 'r', encoding='utf-8') as f:
                    cached_data = json.loads(await f.read())
                
                law = UkrainianLaw(**cached_data)
                
                # Перевірка, чи документ не старіший 7 днів
                fetched_date = datetime.fromisoformat(law.fetched_at.replace('Z', '+00:00'))
                if datetime.utcnow() - fetched_date < timedelta(days=7):
                    logger.info(f"Using cached document: {doc_id}")
                    return law
            except Exception as e:
                logger.warning(f"Cache read error for {doc_id}: {e}")
        
        # Завантаження з мережі
        await self._rate_limit()
        
        try:
            # Спробуємо кілька варіантів URL
            url_variants = [
                f"{self.BASE_URL}/laws/show/{doc_id}/print",
                f"{self.BASE_URL}/laws/show/{doc_id}",
                f"{self.BASE_URL}/laws/show/{doc_id}?find=1"
            ]
            
            response = None
            for url in url_variants:
                try:
                    logger.info(f"Fetching {doc_id} from {url}")
                    response = await self.client.get(url)
                    
                    if response.status_code == 200:
                        break
                    else:
                        logger.debug(f"URL {url} returned {response.status_code}")
                except Exception as e:
                    logger.debug(f"Failed to fetch from {url}: {e}")
                    continue
            
            if not response or response.status_code != 200:
                logger.error(f"Failed to fetch document {doc_id}")
                return None
            
            # Парсинг HTML
            law = UkrainianLaw.from_html(response.text, doc_id)
            
            # Встановлюємо пріоритет
            if doc_id in self.PRIORITY_DOCUMENTS:
                law.priority = self.PRIORITY_DOCUMENTS[doc_id]['priority']
            
            # Зберігаємо в кеш
            try:
                async with aiofiles.open(cache_path, 'w', encoding='utf-8') as f:
                    await f.write(json.dumps(asdict(law), ensure_ascii=False, indent=2))
                logger.info(f"Cached document: {doc_id}")
            except Exception as e:
                logger.warning(f"Failed to cache {doc_id}: {e}")
            
            return law
            
        except httpx.RequestError as e:
            logger.error(f"Network error fetching {doc_id}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error fetching {doc_id}: {e}")
            return None
    
    async def fetch_priority_documents(self) -> List[UkrainianLaw]:
        """Завантажує всі пріоритетні документи"""
        tasks = []
        for doc_id in self.PRIORITY_DOCUMENTS.keys():
            tasks.append(self.fetch_document(doc_id))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        laws = []
        for i, result in enumerate(results):
            doc_id = list(self.PRIORITY_DOCUMENTS.keys())[i]
            
            if isinstance(result, Exception):
                logger.error(f"Error fetching {doc_id}: {result}")
                continue
            
            if result:
                laws.append(result)
                logger.info(f"Successfully fetched: {doc_id} - {result.title}")
            else:
                logger.warning(f"Failed to fetch: {doc_id}")
        
        # Сортуємо за пріоритетом
        laws.sort(key=lambda x: x.priority)
        
        return laws
    
    async def check_for_updates(self) -> Dict[str, bool]:
        """Перевіряє оновлення всіх кешованих документів"""
        updates = {}
        
        cache_files = list(self.cache_dir.glob("*.json"))
        logger.info(f"Checking {len(cache_files)} cached documents for updates")
        
        for cache_file in cache_files:
            try:
                async with aiofiles.open(cache_file, 'r', encoding='utf-8') as f:
                    cached_data = json.loads(await f.read())
                
                doc_id = cached_data['doc_id']
                old_hash = cached_data['content_hash']
                
                # Завантажуємо поточну версію
                current_law = await self.fetch_document(doc_id, force_refresh=False)
                
                if current_law:
                    updated = current_law.content_hash != old_hash
                    updates[doc_id] = updated
                    
                    if updated:
                        logger.info(f"Document updated: {doc_id}")
                    else:
                        logger.debug(f"No updates for: {doc_id}")
                else:
                    updates[doc_id] = False
                    logger.warning(f"Failed to check updates for: {doc_id}")
                    
            except Exception as e:
                logger.error(f"Error checking updates for {cache_file}: {e}")
                updates[cache_file.stem] = False
        
        return updates


# Синхронна обгортка для зручності
class SyncRadaScraper:
    """Синхронна обгортка для парсера"""
    
    def __init__(self, cache_dir: str = "./cache/rada_docs"):
        self.cache_dir = cache_dir
    
    def fetch_priority_documents_sync(self) -> List[UkrainianLaw]:
        """Синхронне завантаження пріоритетних документів"""
        async def _async_fetch():
            async with RadaLegislationScraper(self.cache_dir) as scraper:
                return await scraper.fetch_priority_documents()
        
        return asyncio.run(_async_fetch())
    
    def fetch_document_sync(self, doc_id: str) -> Optional[UkrainianLaw]:
        """Синхронне завантаження одного документа"""
        async def _async_fetch():
            async with RadaLegislationScraper(self.cache_dir) as scraper:
                return await scraper.fetch_document(doc_id)
        
        return asyncio.run(_async_fetch())


# Приклад використання
async def main():
    """Демонстрація роботи парсера"""
    scraper = RadaLegislationScraper()
    
    print("=== Завантаження пріоритетних документів для МОУ ===")
    
    # Завантажуємо всі пріоритетні документи
    laws = await scraper.fetch_priority_documents()
    
    print(f"\n✅ Успішно завантажено {len(laws)} документів:")
    
    for law in laws:
        print(f"\n📄 {law.doc_id}: {law.title}")
        print(f"   Статус: {law.status}")
        print(f"   Дата редакції: {law.revision_date or 'Невідомо'}")
        print(f"   Хеш: {law.content_hash[:16]}...")
        
        # Виводимо перші 200 символів тексту
        preview = law.text[:200].replace('\n', ' ') + "..."
        print(f"   Текст: {preview}")
    
    # Перевіряємо оновлення
    print("\n=== Перевірка оновлень ===")
    updates = await scraper.check_for_updates()
    
    updated_count = sum(1 for updated in updates.values() if updated)
    print(f"Оновлені документи: {updated_count} з {len(updates)}")
    
    await scraper.client.aclose()
    
    return laws


if __name__ == "__main__":
    # Запуск демонстрації
    laws = asyncio.run(main())
