# Dual Agent Studio Pro

> **Автономная мультиагентная среда разработки с разделением пулов аккаунтов, строгим TDD-конвейером, детерминированным QA и удалённым веб-пультом управления.**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![UI: CustomTkinter](https://img.shields.io/badge/GUI-CustomTkinter-blue.svg)](https://github.com/TomSchimansky/CustomTkinter)
[![Architecture: Dual-Pool](https://img.shields.io/badge/Architecture-Dual--Pool%20Orchestrator-5b6cff.svg)]()
[![Platform: Windows 11](https://img.shields.io/badge/Platform-Windows%2011%20%7C%20Cross--Platform-lightgrey.svg)]()

---

## Зачем нужен проект

Обычные одиночные AI-агенты в одном контексте тратят квоту на чтение всего репозитория, смешивают проектирование с отладкой и часто пропускают ошибки без независимой проверки. **Dual Agent Studio Pro** решает это разделением ролей и изолированных контекстов:

1. **Архитектор (PRO-слот #4 — Gemini 4 Neon / Carbon / Helium / Orchestrator / Claude 5.5):**
   Декомпозирует задачу в компактный структурированный `plan.json` (методология TDD) без раздувания контекста.
2. **Воркер (Слоты #1–#3 — Gemini 4 Hydrogen / Gemini Helium):**
   Пошагово реализует файлы строго по спецификациям из `plan.json` с автоматическим переключением слотов при лимитах (`429`) и мягким понижением уровня модели (`xhigh -> high -> medium -> low`) при перегрузке сервера (`503 No capacity available`).
3. **QA-инженер (Локальный `unittest`, без расхода AI-квоты):**
   Детерминированно проверяет синтаксис (`py_compile`) и запускает автотесты проекта (`qa_report.txt`), блокируя приёмку при любом сбое.
4. **Ревьюер (PRO-слот #4 — Gemini 4 Carbon / Neon / Helium / Claude Opus 5.5):**
   Проводит независимый аудит `git diff` и отчёта QA, вынося машинный вердикт `ВЕРДИКТ: ПРИНЯТО` или `ВЕРДИКТ: ОТКЛОНЕНО` (итерация доработки до 5 попыток).

---

## Ключевые возможности

### 1. Двухконтурная система аккаунтов (Слоты #1–#3 и PRO-слот #4)
- **Слоты #1–#3** выделены под массовую генерацию кода (Воркер). При `429` или зависании конвейер автоматически выбирает следующий готовый слот с наибольшим остатком квоты.
- **Слот #4 (PRO)** зарезервирован для Архитектора, Ревьюера и работы пользователя в **Antigravity App**. После завершения, остановки или ошибки конвейера студия гарантированно возвращает активным Слот #4 (синхронизируя Windows Credential Manager, CLI и `google_accounts.json`).
- **Live Connect-RPC мониторинг:** опрос реальных лимитов запущенного Language Server Google Antigravity с привязкой строго к email активной сессии.

### 2. Единый реестр моделей и отказоустойчивость (`model_registry.py`)
- Поддерживаются актуальные линейки **Gemini 4 Neon**, **Gemini 4 Carbon**, **Gemini Helium**, **Gemini 4 Hydrogen**, **Orchestrator (Neon / Carbon)** и **Claude Opus/Sonnet 5.5**.
- Автоматическая остановка итераций на 1-й попытке при региональной блокировке (`Eligibility check failed`) без бессмысленного повтора 5 циклов.
- Фильтрация служебных `init`-заголовков `stream-json` для вывода точной причины ошибки CLI.

### 3. Десктопный GUI и удалённый веб-пульт (LAN + SSH-туннель + QR)
- Интерфейс в тёмной теме **Obsidian Slate** (CustomTkinter + адаптивный веб-дашборд `remote_ui.py`).
- Управление конвейером с ПК или смартфона: выбор проекта, переименование чата, переключение слотов, миллисекундные таймеры этапов, логи, `plan.json`, отчёт QA и аудит качества.
- **Авторизация:** постоянный ключ доступа (`~/.gemini/remote_access_token`) и `HttpOnly`-cookie `studio_token`, чтобы ссылка работала при повторных открытиях без повторного ввода токена.
- **Внешний доступ:** приоритетный обратный SSH-туннель на собственный VPS (конфигурируется через `LAND_VPS_HOST` / `~/.gemini/remote_tunnel_config.json`) с резервным переключением на `localhost.run`.

---

## Архитектура конвейера

```text
                ┌──────────────────────────────┐
                │  Цель / ТЗ проекта (до 100k) │
                └──────────────┬───────────────┘
                               ▼
  [01] Архитектор (Pro #4: G4 Neon / Carbon / Helium / Claude)
       Генерация plan.json (TDD)
                               ▼
  [02] Воркер (Слоты #1–#3: G4 Hydrogen / G4 Helium)
       Реализация задач + авто-ротация 429 / даунгрейд 503
                               ▼
  [03] QA (Локальный python -m unittest, 0 токенов)
       Синтаксис + тесты → qa_report.txt
                               ▼
  [04] Ревьюер (Pro #4: G4 Carbon / Neon / Claude Opus 5.5)
       Аудит diff + QA → ВЕРДИКТ: ПРИНЯТО / ОТКЛОНЕНО
                               ▼
         Автовозврат активного PRO-слота #4
```

---

## Структура проекта

- `app.py` — графическое приложение CustomTkinter (`DualAgentApp`).
- `model_registry.py` — единый реестр актуальных моделей, опций UI, PRO-пулов и цепочек фоллбэка.
- `orchestrator.py` — конвейер выполнения (`run_dual_agent_pipeline`) и CLI-интерфейс.
- `planner.py` — генерация и валидация `plan.json` (Архитектор).
- `worker.py` — пошаговая реализация задач с ротацией слотов и обработкой 503/429 (Воркер).
- `qa_tester.py` — детерминированный запуск `unittest` и формирование `qa_report.txt`.
- `reviewer.py` — аудит изменений по `git diff` и логам QA (Ревьюер).
- `account_manager.py` — управление профилями слотов 1–4, Windows Keyring, Live RPC и квотами.
- `cli_utils.py` — разбор `stream-json`, отслеживание активности процессов и детекторы ошибок CLI.
- `remote_server.py` / `remote_ui.py` — локальный HTTP-сервер, QR-доступ, SSH-туннель и веб-пульт.

---

## Быстрый старт

### Требования
- **ОС:** Windows 11 / 10 (или Linux/macOS для CLI-конвейера)
- **Python:** 3.12+
- **CLI:** `agy` (Google Antigravity CLI), опционально `claude` / `kimi`

### Установка и запуск
```bash
git clone https://github.com/Mark423643/dual-agent-studio.git
cd dual-agent-studio

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python app.py
```

### Проверка тестов и сборка EXE
```bash
python -m unittest discover -s tests
python -m PyInstaller --noconfirm DualAgentStudio.spec
```

### Настройка внешнего SSH-туннеля (опционально)
Для доступа со смартфона через собственный VPS задайте переменные окружения (`LAND_VPS_HOST`, `LAND_VPS_USER`, `LAND_VPS_SSH_PORT`, `LAND_VPS_REMOTE_PORT`, `LAND_VPS_KEY_PATH`) либо создайте локальный файл `~/.gemini/remote_tunnel_config.json`:
```json
{
  "host": "YOUR_VPS_IP",
  "user": "root",
  "ssh_port": 22,
  "remote_port": 8080
}
```

---

## Безопасность и конфиденциальность

- В репозитории не хранятся токены OAuth, пароли, личные email, адреса личных серверов и локальные базы профилей.
- Учётные данные и токен веб-пульта хранятся исключительно локально в `~/.gemini/` и Windows Credential Manager.

---

## Лицензия

Проект распространяется под лицензией [MIT](LICENSE).
