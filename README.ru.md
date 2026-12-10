# MultiTool Relay

MultiTool Relay подключает модели из авторизованного MultiTool Desktop к OpenCode и T3 Code. Это независимый проект для Windows x64, распространяемый под лицензией MIT.

## OpenCode 2

Из папки репозитория запустите в PowerShell:

```powershell
.\install.ps1
```

Перезапустите MultiTool и откройте OpenCode. Выберите модель в группе **MultiTool Relay**. Разрешениями, вызовами инструментов, скиллами и MCP управляет OpenCode. Для проверки соединения используйте `.\install.ps1 -Doctor -Live`.

## T3 Code

Закройте T3 Code и выполните из папки репозитория одну команду.

```powershell
.\install.ps1 -T3
```

Команда регистрирует Relay в MultiTool, настраивает провайдер OpenCode и добавляет его в T3. Установщик находит совместимый OpenCode 2 CLI или скачивает версию 2.3.0 для Windows x64 с проверкой SHA-256. Путь к своему CLI можно указать через `-OpenCodeBinary`. T3 запускает CLI в фоне. Приложение OpenCode Desktop устанавливать необязательно.

Перезапустите MultiTool, откройте T3 и выберите модель в группе **MultiTool Relay (OpenCode)**. В режиме **Под контролем** (Supervised) T3 показывает запросы OpenCode на подтверждение. OpenCode использует настройки проекта, его инструменты, скиллы и MCP.

`.\install.ps1 -T3 -Doctor -Live` проверяет регистрацию, список моделей и живой ответ. Для удаления закройте T3 и выполните `.\install.ps1 -T3 -Uninstall`. Команда снимает регистрацию Relay и сохраняет лимиты моделей для повторной установки. Прямое подключение к сессиям MultiTool доступно через [адаптер ACP](ACP.md). Результаты проверок и ограничения моделей описаны в [VALIDATION](VALIDATION.md).

[Английская документация](README.md) · [Настройка ACP](ACP.md) · [Журнал изменений](CHANGELOG.md)
