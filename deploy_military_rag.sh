#!/bin/bash
# deploy_military_rag.sh
# Скрипт розгортання Military RAG System для Ubuntu/Debian

set -e

echo "========================================="
echo "  Military RAG System Deployment Script  "
echo "========================================="
echo ""

# Кольори для виводу
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Функції для логування
log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Конфігурація
PROJECT_DIR="/opt/military_rag"
CACHE_DIR="$PROJECT_DIR/cache"
MODEL_DIR="$PROJECT_DIR/models"
LOG_DIR="$PROJECT_DIR/logs"
BACKUP_DIR="$PROJECT_DIR/backups"

# Крок 1: Оновлення системи
log_info "Крок 1: Оновлення системних пакетів"
sudo apt-get update && sudo apt-get upgrade -y

# Крок 2: Встановлення Docker та Docker Compose
log_info "Крок 2: Встановлення Docker"
if ! command -v docker &> /dev/null; then
    sudo apt-get install -y docker.io docker-compose-v2
    sudo systemctl enable docker
    sudo systemctl start docker
    sudo usermod -aG docker $USER
    log_info "Docker встановлено"
else
    log_info "Docker вже встановлений"
fi

# Крок 3: Створення структури директорій
log_info "Крок 3: Створення директорій проекту"
sudo mkdir -p $PROJECT_DIR
sudo mkdir -p $CACHE_DIR $MODEL_DIR $LOG_DIR $BACKUP_DIR

# Налаштування прав
sudo chown -R $USER:$USER $PROJECT_DIR
sudo chmod -R 775 $PROJECT_DIR

# Крок 3.4: Встановлення системних залежностей для lxml
log_info "Крок 3.4: Встановлення системних залежностей для lxml"
sudo apt-get install -y libxml2-dev libxslt1-dev

# Крок 3.5: Встановлення python3-venv та python3-dev
log_info "Крок 3.5: Встановлення python3-venv та python3-dev"
sudo apt-get install -y python3-venv
sudo apt-get install -y python3-dev # Added this line

# Крок 3.6: Створення віртуального середовища та встановлення залежностей
log_info "Крок 3.6: Створення віртуального середовища та встановлення залежностей"
VENV_DIR="$PROJECT_DIR/venv"
python3 -m venv $VENV_DIR
log_info "Віртуальне середовище створено у $VENV_DIR"
log_info "Встановлення залежностей у віртуальне середовище"
$VENV_DIR/bin/pip install -r /home/ubuntu/requirements.txt

# Крок 4: Завантаження моделей
log_info "Крок 4: Завантаження моделей машинного навчання"
cd $MODEL_DIR

# MamayLM 12B (українська модель)
if [ ! -f "$MODEL_DIR/mamaylm-gemma-3-12b-it-v1.0.q4_k_m.gguf" ]; then
    log_info "Завантаження MamayLM 12B (Q4_K_M)..."
    wget https://huggingface.co/INSAIT-Institute/MamayLM-Gemma-3-12B-IT-v1.0-GGUF/resolve/main/mamaylm-gemma-3-12b-it-v1.0.Q4_K_M.gguf \
        -O mamaylm-gemma-3-12b-it-v1.0.Q4_K_M.gguf
else
    log_info "MamayLM 12B (Q4_K_M) вже завантажена"
fi

# Embedding модель
if [ ! -d "$MODEL_DIR/multilingual-e5-large" ]; then
    log_info "Завантаження embedding моделі..."
    $VENV_DIR/bin/python -c "
from sentence_transformers import SentenceTransformer
import os

model_dir = '$MODEL_DIR/multilingual-e5-large'
if not os.path.exists(model_dir):
    print('Downloading multilingual-e5-large...')
    model = SentenceTransformer('intfloat/multilingual-e5-large')
    model.save(model_dir)
    print('Model downloaded successfully')
else:
    print('Model already exists')
"
else
    log_info "Embedding модель вже завантажена"
fi

# Крок 5: Налаштування SSL сертифікатів
log_info "Крок 5: Налаштування SSL сертифікатів"
SSL_DIR="$PROJECT_DIR/nginx/ssl"
sudo mkdir -p $SSL_DIR

if [ ! -f "$SSL_DIR/server.crt" ] || [ ! -f "$SSL_DIR/server.key" ]; then
    log_info "Генерація самопідписаних сертифікатів..."
    openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
        -keyout $SSL_DIR/server.key \
        -out $SSL_DIR/server.crt \
        -subj "/C=UA/ST=Kyiv/L=Kyiv/O=Military RAG System/CN=rag.local" \
        2>/dev/null
    
    sudo chmod 600 $SSL_DIR/server.key
    log_info "SSL сертифікати згенеровано"
else
    log_info "SSL сертифікати вже існують"
fi

# Крок 6: Налаштування аутентифікації
log_info "Крок 6: Налаштування базової аутентифікації"
HTPASSWD_DIR="$PROJECT_DIR/nginx/htpasswd"
sudo mkdir -p $HTPASSWD_DIR

if [ ! -f "$HTPASSWD_DIR/.htpasswd" ]; then
    log_warn "Пропущено створення .htpasswd"
else
    log_info "Файл аутентифікації вже існує"
fi

# Крок 7: Копіювання конфігураційних файлів
log_info "Крок 7: Копіювання конфігураційних файлів"
cd /home/ubuntu

# Dockerfile для API
cat > $PROJECT_DIR/Dockerfile.api << 'EOF'
FROM python:3.10-slim

WORKDIR /app

# Встановлення системних залежностей
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# Копіювання вимог
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копіювання коду
COPY military_rag_api.py .
COPY military_rag_engine.py .
COPY rada_parser_enhanced.py .

# Створення користувача без привілеїв
RUN useradd -m -u 1000 raguser && chown -R raguser:raguser /app
USER raguser

# Запуск додатку
CMD ["python", "military_rag_api.py"]
EOF

# Dockerfile для синхронізації
cat > $PROJECT_DIR/Dockerfile.sync << 'EOF'
FROM python:3.10-slim

WORKDIR /app

# Встановлення системних залежностей
RUN apt-get update && apt-get install -y \
    curl \
    cron \
    && rm -rf /var/lib/apt/lists/*

# Копіювання вимог
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копіювання коду синхронізації
COPY sync_worker.py .
COPY rada_parser_enhanced.py .

# Налаштування cron
COPY sync.cron /etc/cron.d/sync-cron
RUN chmod 0644 /etc/cron.d/sync-cron && crontab /etc/cron.d/sync-cron

# Створення користувача без привілеїв
RUN useradd -m -u 1001 syncuser && chown -R syncuser:syncuser /app
USER syncuser

# Запуск cron та робота
CMD cron && python sync_worker.py
EOF

cp /home/ubuntu/requirements.txt $PROJECT_DIR/requirements.txt
cp /home/ubuntu/military_rag_api.py $PROJECT_DIR/military_rag_api.py
cp /home/ubuntu/military_rag_engine.py $PROJECT_DIR/military_rag_engine.py
cp /home/ubuntu/rada_parser_enhanced.py $PROJECT_DIR/rada_parser_enhanced.py
cp /home/ubuntu/sync_worker.py $PROJECT_DIR/sync_worker.py
cp /home/ubuntu/sync.cron $PROJECT_DIR/sync.cron
cp /home/ubuntu/docker-compose.yml $PROJECT_DIR/docker-compose.yml

# Конфігурація Nginx
NGINX_CONF_DIR="$PROJECT_DIR/nginx"
sudo mkdir -p $NGINX_CONF_DIR

cat > $NGINX_CONF_DIR/nginx.conf << 'EOF'
events {
    worker_connections 1024;
}

http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    
    # Логування
    log_format main '$remote_addr - $remote_user [$time_local] "$request" '
                    '$status $body_bytes_sent "$http_referer" '
                    '"$http_user_agent" "$http_x_forwarded_for"';
    
    access_log /var/log/nginx/access.log main;
    error_log /var/log/nginx/error.log warn;
    
    # Основні налаштування
    sendfile on;
    tcp_nopush on;
    tcp_nodelay on;
    keepalive_timeout 65;
    types_hash_max_size 2048;
    client_max_body_size 10M;
    
    # Налаштування SSL
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-RSA-AES256-GCM-SHA512:DHE-RSA-AES256-GCM-SHA512:ECDHE-RSA-AES256-GCM-SHA384:DHE-RSA-AES256-GCM-SHA384;
}
EOF

log_info "Запуск docker-compose"
cd $PROJECT_DIR
sudo docker-compose up -d --build