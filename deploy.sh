#!/bin/bash
# ════════════════════════════════════════════
#   OneStep Bot — скрипт деплоя на VPS
#   Использование:
#     bash deploy.sh --setup   # первичная настройка
#     bash deploy.sh           # обновление
# ════════════════════════════════════════════

set -e
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
log()  { echo -e "${GREEN}[OK]${NC} $1"; }
warn() { echo -e "${YELLOW}[!!]${NC} $1"; }
err()  { echo -e "${RED}[ERR]${NC} $1"; exit 1; }

# ── Первичная настройка ─────────────────────
if [[ "$1" == "--setup" ]]; then
    log "Установка Docker..."
    apt-get update -qq
    apt-get install -y -qq docker.io docker-compose curl git

    systemctl enable docker
    systemctl start docker

    if [ ! -f .env ]; then
        cp .env.example .env
        warn ".env создан из шаблона. Заполни: nano .env"
        warn "Обязательные поля: BOT_TOKEN, GROQ_API_KEY, ADMIN_IDS"
    else
        warn ".env уже существует, не перезаписываем"
    fi

    log "Настройка завершена. Заполни .env и запусти: bash deploy.sh"
    exit 0
fi

# ── Проверки перед деплоем ──────────────────
[ -f .env ] || err ".env не найден. Запусти: bash deploy.sh --setup"

source .env
[ -n "$BOT_TOKEN" ]    || err "BOT_TOKEN не задан в .env"
[ -n "$GROQ_API_KEY" ] || warn "GROQ_API_KEY не задан — ИИ-функции недоступны"
[ -n "$ADMIN_IDS" ]    || warn "ADMIN_IDS не задан — admin-панель недоступна"

log "Всё готово к деплою"

# ── Обновление кода ─────────────────────────
if [ -d .git ]; then
    log "Обновление кода из git..."
    git pull --rebase origin main
fi

# ── Сборка и запуск ─────────────────────────
log "Остановка старых контейнеров..."
docker-compose down --remove-orphans 2>/dev/null || true

log "Сборка образа..."
docker-compose build --no-cache

log "Запуск..."
docker-compose up -d

# ── Проверка ────────────────────────────────
sleep 3
if docker-compose ps | grep -q "Up"; then
    log "✅ Бот запущен!"
    echo ""
    echo "  Логи:      docker-compose logs -f"
    echo "  Статус:    docker-compose ps"
    echo "  Остановка: docker-compose down"
else
    err "Контейнер не поднялся. Проверь: docker-compose logs"
fi