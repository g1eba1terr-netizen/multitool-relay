# MultiTool Relay

MultiTool Relay подключает модели из авторизованного MultiTool Desktop к OpenCode и сам MultiTool как ACP-агента к T3 Code. Это независимый проект для Windows x64, распространяемый под лицензией MIT.

## OpenCode 2

Из папки репозитория запустите в PowerShell:

```powershell
.\install.ps1
```

Перезапустите MultiTool и откройте OpenCode. Выберите модель в группе **MultiTool Relay**. Разрешениями, вызовами инструментов, скиллами и MCP управляет OpenCode. Для проверки соединения используйте `.\install.ps1 -Doctor -Live`.

## T3 Code

Закройте T3 Code и зарегистрируйте нужную папку проекта:

```powershell
python -B setup_acp.py 'C:\path\to\project' --global-worker --read-only
python -B setup_t3.py
```

Откройте этот проект в MultiTool и перезапустите MultiTool, если он уже был запущен при настройке. Добавьте ту же папку в T3 Code и выберите **MultiTool Relay**. Для ACP нужен Node.js 22 или новее. Параметр `--read-only` включает нативное чтение файлов выбранного проекта.

ACP поддерживает текст, выбор модели, продолжение активной сессии и отмену. Запись файлов, shell, MCP клиента и загрузка сессии после переподключения пока выходят за рамки ACP-адаптера. В OpenCode доступны собственные инструменты клиента. Подробности проверок и ограничения отдельных моделей описаны в [VALIDATION](VALIDATION.md).

[Английская документация](README.md) · [Настройка ACP](ACP.md) · [Журнал изменений](CHANGELOG.md)
