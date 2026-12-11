<p align="center">
  <img src="assets/cover.jpg" alt="MultiTool Relay — локальный мост моделей для OpenCode и T3 Code на Windows" width="100%">
</p>

<p align="center">
  <a href="https://github.com/g1eba1terr-netizen/multitool-relay/actions/workflows/test.yml"><img src="https://github.com/g1eba1terr-netizen/multitool-relay/actions/workflows/test.yml/badge.svg" alt="Windows CI"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6?logo=windows&logoColor=white" alt="Windows x64">
  <img src="https://img.shields.io/badge/python-3.11%E2%80%933.14-3776AB?logo=python&logoColor=white" alt="Python 3.11-3.14">
  <img src="https://img.shields.io/badge/license-MIT-22C55E" alt="MIT License">
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>Русский</strong>
</p>

---

**MultiTool Relay** позволяет использовать модели из вашего установленного **MultiTool Desktop** (DeepSeek V4.1 Flash, GigaChat 4 MoA и другие) напрямую внутри **OpenCode 2** и **T3 Code** на Windows.

Вам не нужно ничего настраивать в самом MultiTool или добавлять туда свои проекты — достаточно, чтобы MultiTool Desktop был запущен и в нём был выполнен вход. Все проекты, файлы, терминал, Git, подтверждения действий, навыки, MCP-серверы и встроенный браузер работают в OpenCode и T3 Code так же, как со встроенными моделями.

> [!NOTE]
> MultiTool, OpenCode и T3 Code — независимые приложения. MultiTool Relay — локальный мост (`127.0.0.1`), который работает только на вашем компьютере и использует вашу активную сессию MultiTool Desktop.

---

## Что работает

В обоих приложениях (**OpenCode 2** и **T3 Code**) через модели MultiTool Relay доступен полноценный рабочий процесс:

- **Код и файлы:** чтение, поиск, редактирование и патчи в ваших проектах.
- **Терминал:** выполнение команд, тестов и сборок.
- **Контроль и безопасность:** диалоги подтверждения и отклонения правок/команд (в T3 Code выберите режим **Под контролем**).
- **Расширения:** проектные навыки (`SKILL.md`), MCP-серверы, Git и встроенный браузер выбранного приложения.
- **Файлы во вложениях:** изображения (PNG, JPEG, WebP) и текстовые PDF на всех моделях; сканы PDF (без текстового слоя) — на GigaChat 4 MoA.
- **Сторонние клиенты:** локальный мост на `http://127.0.0.1:37923` поддерживает OpenAI API (`/v1/chat/completions`), Anthropic API (`/v1/messages`, например для Claude Code) и диагностику (`/health`).

```mermaid
flowchart LR
    OC["OpenCode 2"] --> Relay["MultiTool Relay\n127.0.0.1:37923"]
    T3["T3 Code"] --> Relay
    Other["OpenAI / Anthropic\nклиенты"] --> Relay
    Relay --> MT["MultiTool Desktop\n(активный вход)"]
    MT --> Models["DeepSeek V4.1 Flash\nGigaChat 4 MoA\nDeepSeek V4 Flash · GigaChat 4"]
```

---

## Что установить заранее

| Что нужно | Комментарий |
| --- | --- |
| **Windows 10 или 11 (64-bit)** | Установка идёт в профиль пользователя, права администратора не нужны. |
| **[MultiTool Desktop](https://multitool.works/)** | Войдите в свой аккаунт и держите приложение запущенным во время работы. |
| **[Python 3.11–3.14 (64-bit)](https://www.python.org/downloads/windows/)** | Обычный CPython с `pip`. Установщик найдёт его сам через `PATH` или `py.exe`. |
| **[OpenCode 2](https://opencode.ai/download)** и/или **[T3 Code](https://t3.codes/download)** | Если вы ставите только для T3 Code, установщик при необходимости сам скачает и проверит нужный OpenCode CLI. |

Проверено на **OpenCode 2.3.0–2.5.1** и **T3 Code 0.1.13**.

---

## Установка за 1 минуту

1. Скачайте и распакуйте ZIP репозитория (или клонируйте через Git).
2. Если открыт **T3 Code**, закройте его перед установкой.
3. Запустите **`install.cmd`** двойным кликом или в PowerShell из папки репозитория:

```powershell
.\install.cmd
```

Выберите нужный вариант в меню (или передайте его сразу параметром):

| Вариант в меню | Для кого | Команда без меню |
| --- | --- | --- |
| `1. OpenCode only` | Если пользуетесь только OpenCode 2 | `.\install.cmd -Target OpenCode` |
| `2. T3 Code only` | Если пользуетесь только T3 Code | `.\install.cmd -Target T3` |
| `3. OpenCode and T3 Code` | Если пользуетесь обоими приложениями | `.\install.cmd -Target Both` |

4. **Перезапустите MultiTool Desktop**, затем откройте ваше приложение:
   - В **OpenCode** выберите модель из группы **MultiTool Relay**.
   - В **T3 Code** выберите **MultiTool Relay (OpenCode) → MultiTool DeepSeek V4.1 Flash** (для подтверждения команд и правок включите режим **Под контролем**).

Если ваш OpenCode CLI лежит в нестандартной папке, можно указать путь через `-OpenCodeBinary <путь>`.

---

## Какую модель выбрать

| Модель | Работа с инструментами | Картинки | PDF | Рекомендация |
| --- | --- | --- | --- | --- |
| **MultiTool DeepSeek V4.1 Flash** | Отлично | Да | Текстовые | **Основной выбор** для кода, терминала, MCP, навыков и браузера. |
| **MultiTool GigaChat 4 MoA** | Отлично | Да | Текст и сканы | Лучший выбор для сканов PDF (без текстового слоя) и сложных задач. |
| **MultiTool DeepSeek V4 Flash** | Базовая | Да | Текстовые | Подходит для коротких задач; на длинных цепочках может останавливаться раньше. |
| **MultiTool GigaChat 4** | Базовая | Да | Текстовые | Подходит для простых запросов; медленнее на многошаговых задачах. |

### Важные особенности
- **MultiTool должен оставаться запущенным** в фоне (его окно можно просто свернуть).
- **Ответ при работе с инструментами появляется целиком** после завершения шага, а не печатается посимвольно — это нормально.
- **Аудио и видео** во вложениях не поддерживаются.

---

## Проверка, обновление и удаление

### Проверить, что всё работает

```powershell
.\install.cmd -Monitor              # открыть живой монитор в браузере (мысли, генерация, инструменты)
.\install.cmd -Status               # краткий статус в терминале
.\install.cmd -Doctor -Live         # если ставили только OpenCode
.\install.cmd -T3 -Doctor -Live     # если ставили T3 Code или оба приложения
```

### Обновиться до новой версии

Закройте T3 Code, скачайте свежую версию репозитория, снова запустите `.\install.cmd -Target <OpenCode|T3|Both>` и перезапустите MultiTool. Все ваши проекты, чаты, локальный ключ и настройки сохранятся.

### Откатить или полностью удалить

- **Отменить последнее изменение установщика:** `.\install.cmd -Rollback`
- **Временно отключить** (с сохранением настроек лимитов): `.\install.cmd -T3 -Uninstall`
- **Полностью удалить Relay** (сначала закройте MultiTool, T3 Code и OpenCode):

```powershell
.\install.cmd -Uninstall -Purge
```

Удаление снимает только интеграцию Relay и удаляет его служебную папку — ваши приложения, аккаунты, проекты, чаты и другие провайдеры не затрагиваются.

---

[Подробная совместимость и тесты](VALIDATION.md) · [Прямое подключение ACP](ACP.md) · [История изменений](CHANGELOG.md) · [Участие в разработке](CONTRIBUTING.md) · [Безопасность](SECURITY.md) · [Лицензия](LICENSE)
