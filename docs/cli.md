# MultiTool Relay · CLI

[Быстрый старт](../README.md#quick-start) · [Виджет](../README.ru.md) · [English](../README.en.md) · [Tests](#tests)

Для обычной установки используйте **MultiTool-Relay-Setup.exe**. Здесь описана альтернатива для исходников и диагностики. Команды `install.cmd` выполняются в **PowerShell из корня репозитория**, а не из папки `docs`. Отдельный Python требуется именно для `install.cmd`.

**Source users:** extract the full repository, including `wheelhouse`. Run these commands in PowerShell from the repository root. The standalone Windows EXE already includes Python. The source installer requires 64-bit CPython with pip.

<a name="verify"></a>

## Проверить EXE / Verify the installer

Если вместе с установщиком получена контрольная сумма из доверенного источника, сравните её с результатом команды ниже. Выполняйте её **из папки со скачанным EXE**. Для установки из исходников этот шаг не нужен.

```powershell
(Get-FileHash -LiteralPath .\MultiTool-Relay-Setup.exe -Algorithm SHA256).Hash
```

Должны совпасть все 64 символа SHA-256, регистр букв не важен. Если есть файл `MultiTool-Relay-Setup.exe.sha256`, контрольная сумма в нём стоит перед именем файла. При несовпадении не запускайте EXE. Контрольная сумма проверяет целостность файла, но не заменяет подпись издателя.

**Compare all 64 hex digits** with the SHA-256 value from a trusted source. Do not run the installer if they differ. A checksum is not a publisher signature.

## Установка из исходников / Source setup

1. На Windows 10 или 11 x64 установите [обычный CPython 3.11–3.14 x64 с pip](https://www.python.org/downloads/windows/). Установщик ищет его через `PATH` или `py.exe`.
2. Установите [MultiTool Desktop](https://multitool.works/), войдите в аккаунт. Подготовьте [OpenCode 2](https://opencode.ai/download) и/или [T3 Code](https://t3.codes/download). Закройте T3 перед настройкой.
3. Скачайте ZIP репозитория через **Code → Download ZIP**, распакуйте его целиком и откройте PowerShell в папке с `install.cmd`. Запустите `.\install.cmd` и выберите один вариант из меню. Для установки без меню выполните **только одну** из команд ниже.
4. Запустите или полностью перезапустите MultiTool, затем откройте выбранные приложения. [Проверьте модель в новом чате](../README.md#quick-start).

| Выбор / Target | Команда / Command | Где появятся модели |
| :--- | :--- | :--- |
| 1 · OpenCode only | `.\install.cmd -Target OpenCode` | В общем профиле OpenCode 2. |
| 2 · T3 Code only | `.\install.cmd -Target T3` | В T3, через отдельный `t3-opencode.json`. |
| 3 · Both | `.\install.cmd -Target Both` | В обоих приложениях через общий профиль OpenCode. |

**Не найден OpenCode CLI?** Требуется ветка 2.x, версия 2.0.18 или новее. Вариант T3 при отсутствии CLI скачает закреплённую версию с GitHub и проверит SHA-256. Для остальных вариантов сначала установите CLI. Если он лежит вне стандартных папок, подставьте путь к своему `opencode.exe`:

```powershell
.\install.cmd -Target Both -OpenCodeBinary "C:\Tools\OpenCode\opencode.exe"
```

**What changes:** Relay registers a MultiTool plugin and an OpenCode provider. T3-only uses a dedicated configuration and can download a verified OpenCode CLI if needed. Both uses the global OpenCode profile. Finish tasks and close T3 first, then restart MultiTool and reopen your clients.

<a name="checks"></a>

## Диагностика / Checks

Эти команды **не отправляют запрос модели**. Для проверки связи MultiTool должен работать. Без `-Live` проверка сравнивает настройки и список моделей, но не проверяет ответы.

| Команда / Command | Результат / Result |
| :--- | :--- |
| `.\install.cmd -Status` | Состояние моста и текущего запроса / bridge status |
| `.\install.cmd -Doctor` | Настройки и каталог OpenCode / OpenCode registration and catalog |
| `.\install.cmd -T3 -Doctor` | Для T3 и обоих приложений: дополнительно проверяет регистрацию T3 и командную версию OpenCode / T3 driver and catalog |
| `.\install.cmd -Widget` | Открыть виджет / launch the widget |
| `.\install.cmd -Monitor` | Открыть монитор в браузере / open the web monitor |

**Проверка с реальным запросом** расходует лимит MultiTool. Выберите одну команду. Обе отправляют короткий запрос DeepSeek V4.1 Flash через Relay и проверяют ответ `899`. Это не тест всех четырёх моделей или окна T3. **Live checks use quota** and verify a single model through the bridge, not a desktop conversation.

```powershell
.\install.cmd -Doctor -Live       # OpenCode
.\install.cmd -T3 -Doctor -Live   # T3 / Both
```

**Демо без моделей / Offline widget demo.** Тестовые задачи, решения по разрешениям отключены. Для просмотра примера из исходников:

```powershell
powershell.exe -STA -File .\widget.ps1 -Demo -Expanded
```

<a name="maintenance"></a>

## Обновление и удаление / Maintenance

Если вы устанавливали Relay через EXE, используйте тот же мастер для управления приложением и ярлыками. Эти команды предназначены для установки **из исходников**.

Перед изменениями завершите задачи и закройте T3. Для обновления повторите установку из новой версии репозитория с прежним `-Target`. После изменений перезапустите MultiTool и выбранные приложения.

| Цель / Action | Команда / Command | Эффект |
| :--- | :--- | :--- |
| Откат / Rollback | `.\install.cmd -Rollback` | Возвращает предыдущее состояние файлов последней операции, если позже их не изменяли вручную. |
| Отключить / Disable | `.\install.cmd -T3 -Uninstall` | Отключает интеграцию, оставляет локальные данные Relay, настройки лимитов и загруженную CLI. |
| Полностью удалить / Purge | `.\install.cmd -Uninstall -Purge` | Удаляет регистрацию и служебные файлы Relay, включая локальный ключ, историю моста и данные отката. |

**Перед полным удалением** закройте виджет, MultiTool, T3 и OpenCode. Команда `-Purge` необратима. Проекты и чаты в приложениях остаются. Если файлы заняты, закройте использующие их процессы и повторите удаление.

**EXE users:** use Setup for shortcuts and app maintenance. For source installs, rerun the same target to update. Close all connected apps before purge. Purge permanently deletes Relay data and rollback files but does not delete projects or client chats.

## Подключение / Local API

Relay принимает запросы на `127.0.0.1:37923`. Есть совместимые маршруты `/v1/chat/completions`, `/v1/messages`, `/v1/models` и диагностика `/health`. Это локальный интерфейс, а не отдельный API-аккаунт: запрос обрабатывает сервис MultiTool с лимитами вашего аккаунта. Не открывайте порт наружу и не передавайте локальный ключ, журналы с данными проекта или ссылку из монитора другим людям.

В режиме T3 для работы с инструментами используйте **OpenCode** (в старом профиле: **MultiTool Relay (OpenCode)**). [Прямой ACP](../ACP.md) имеет другой набор возможностей. Вызовы инструментов могут буферизоваться до проверки аргументов. Остановка локального запроса не гарантирует немедленного прекращения обработки у провайдера.

## Tests

For a development checkout with Node.js 22+ and 64-bit CPython 3.11–3.14, run the [Windows CI checks](../.github/workflows/test.yml) from the repository root. A failure stops the loop.

```powershell
foreach ($test in 'test_engine.mjs','test_reliability.mjs','test_moa_recovery.mjs','test_deepseek_recovery.mjs','test_acp.mjs') {
    node $test
    if ($LASTEXITCODE -ne 0) { throw "Failed: $test" }
}
foreach ($test in 'test_bridge.py','test_hardening.py','test_install.py') {
    python -B $test
    if ($LASTEXITCODE -ne 0) { throw "Failed: $test" }
}
```

Дополнительно проверьте локальные фикстуры сессий и демонстрационный виджет. Эти проверки не подтверждают, что конкретный аккаунт и версия клиента получат живой ответ.

```powershell
python -B test_relay_sessions.py
python -B test_widget.py
```

[Compatibility & known limits](../VALIDATION.md) · [Security](../SECURITY.md) · [Contributing](../CONTRIBUTING.md)
