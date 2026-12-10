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

**MultiTool Relay** подключает модели из вашей активной сессии **MultiTool Desktop** в **OpenCode 2** и **T3 Code** на Windows. MultiTool отвечает только за генерацию модели, а файлы, терминал, подтверждения, навыки, MCP-серверы и встроенный браузер работают нативно через выбранное приложение.

> [!NOTE]
> MultiTool, OpenCode и T3 Code — независимые продукты. MultiTool Relay — самостоятельный локальный мост (`127.0.0.1`), использующий уже выполненный вход в MultiTool Desktop на вашем компьютере.

---

## Как это работает

```mermaid
flowchart LR
    OC["OpenCode 2 Desktop / CLI"] --> Relay["MultiTool Relay\n127.0.0.1:37923"]
    T3["T3 Code Desktop\n(драйвер OpenCode)"] --> Relay
    Relay --> MT["MultiTool Desktop\n(активная сессия)"]
    MT --> Models["DeepSeek V4.1 Flash\nGigaChat 4 MoA\nDeepSeek V4 Flash · GigaChat 4"]
```

- **OpenCode 2:** локальный OpenAI-совместимый провайдер **MultiTool Relay**. OpenCode управляет инструментами, правами проекта, навыками, MCP, плагинами и встроенным браузером.
- **T3 Code:** провайдер **MultiTool Relay (OpenCode)** на встроенном драйвере OpenCode. T3 показывает чат, запросы подтверждения (**Под контролем**) и свой встроенный браузер (`preview_*`).
- **Claude Code / Anthropic-клиенты:** локальный мост также поддерживает `/v1/messages` (авторизация по `x-api-key` или `Bearer` из `%LOCALAPPDATA%\MultiToolOpenCodeBridgeGlobal\local.key`) и диагностику `GET /health`.

---

## Что нужно установить заранее

| Требование | Зачем нужно |
| --- | --- |
| **Windows 10 или 11 x64** | Установка выполняется в профиль текущего пользователя без прав администратора. |
| **[MultiTool Desktop](https://multitool.works/)** | Войдите в аккаунт и держите приложение запущенным во время работы с Relay. |
| **[Python 3.11–3.14 (64-bit)](https://www.python.org/downloads/windows/)** | CPython с `pip`. Установщик найдёт `python.exe` в `PATH` или через `py.exe`. |
| **[OpenCode 2](https://opencode.ai/download)** и/или **[T3 Code Desktop](https://t3.codes/download)** | В режиме «только T3» установщик сам найдёт OpenCode CLI или скачает проверенную версию. |

Для моделей Relay достаточно входа в **MultiTool**. Локальный ключ генерируется автоматически. Проверено на **OpenCode 2.3.0–2.5.1** и **T3 Code 0.1.13**.

---

## Быстрый старт

1. Клонируйте репозиторий или скачайте и распакуйте ZIP.
2. Закройте **T3 Code** перед установкой.
3. Запустите установщик из папки репозитория (двойным кликом по `install.cmd` или в терминале):

```powershell
.\install.cmd
```

*(или `.\install.ps1`, если в PowerShell разрешён запуск скриптов)*

| Пункт меню | Что настраивается | Команда без меню |
| --- | --- | --- |
| `1. OpenCode only` | Провайдер в установленном OpenCode 2. | `.\install.cmd -Target OpenCode` |
| `2. T3 Code only` | Провайдер в T3 с отдельным конфигом CLI (при необходимости скачает OpenCode CLI). | `.\install.cmd -Target T3` |
| `3. OpenCode and T3 Code` | Провайдер в обоих клиентах. | `.\install.cmd -Target Both` |

4. **Перезапустите MultiTool Desktop** и откройте выбранный клиент:
   - **OpenCode:** выберите модель из группы **MultiTool Relay**.
   - **T3 Code:** выберите **MultiTool Relay (OpenCode) → MultiTool DeepSeek V4.1 Flash** и режим **Под контролем**, чтобы видеть запросы подтверждения.

Для нестандартного пути CLI передайте `-OpenCodeBinary <путь>`. Также можно запускать напрямую: `python -B setup_global.py --target opencode|t3|both`.

---

## Проверка, обновление и удаление

### Диагностика

```powershell
.\install.cmd -Doctor -Live         # для режима OpenCode
.\install.cmd -T3 -Doctor -Live     # для режима T3 или Оба
```

### Обновление

Закройте T3 Code, скачайте новую версию репозитория, повторно запустите `.\install.cmd -Target <OpenCode|T3|Both>` и перезапустите MultiTool. Локальный ключ, лимиты моделей, проекты и чаты сохранятся.

### Откат и удаление

- **Откатить последнее изменение установщика:** `.\install.cmd -Rollback`
- **Временное отключение** (сохраняет скачанный CLI и лимиты моделей): `.\install.cmd -T3 -Uninstall`
- **Полное удаление** (сначала закройте MultiTool, T3 и OpenCode):

```powershell
.\install.cmd -Uninstall -Purge
```

Удаление затрагивает только регистрацию и файлы Relay — приложения, аккаунты, сторонние провайдеры, проекты и чаты остаются нетронутыми.

---

## Модели и возможности

| Модель | Инструменты, навыки, MCP | Картинки (PNG/JPEG/WebP) | PDF | Рекомендация |
| --- | --- | --- | --- | --- |
| **MultiTool DeepSeek V4.1 Flash** | Рекомендуется | Да | Нет | Основная модель для кода, MCP, навыков и браузера. |
| **MultiTool GigaChat 4 MoA** | Рекомендуется | Да | Да | Поддерживает текстовые и растровые PDF, стабильна на цепочках. |
| **MultiTool DeepSeek V4 Flash** | Короткие цепочки | Да | Нет | На длинных цепочках возможны ранние остановки. |
| **MultiTool GigaChat 4** | Короткие цепочки | Да | Нет | Медленнее на многошаговых задачах. |

### Полезно знать

- **Браузер:** в OpenCode Desktop используется встроенный браузер OpenCode (через Code Mode). В T3 Code плагин браузера OpenCode отключается автоматически, чтобы T3 использовал собственные `preview_*` инструменты ([документация T3](https://t3.codes/docs/browser)).
- **Правила проекта OpenCode:** если в проекте стоит `"*": "deny"`, разрешаются только явно указанные исключения — используйте `"ask"` для нужных инструментов, чтобы сохранить запросы подтверждения.
- **Буферизация при инструментах:** когда включены инструменты, ответ приходит целиком по завершении шага (без посимвольного стриминга), чтобы в чат не попадала служебная разметка при проверке и повторе вызова.
- **Если T3 пишет `This T3 home is unavailable`:** профиль уже занят другим процессом `t3 serve` — завершите его и снова откройте T3 Desktop.

---

[Результаты проверок и совместимость](VALIDATION.md) · [Прямой ACP](ACP.md) · [Журнал изменений](CHANGELOG.md) · [Участие в разработке](CONTRIBUTING.md) · [Безопасность](SECURITY.md) · [Лицензия](LICENSE)
