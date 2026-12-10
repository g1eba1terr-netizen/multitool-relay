# MultiTool Relay

Модели из MultiTool Desktop в T3 Code и OpenCode на Windows. Relay настраивает локального провайдера, а инструменты, правки, команды, скиллы и MCP работают через OpenCode.

## Что установить заранее

| Требование | Для чего |
| --- | --- |
| Windows 10 или 11 x64 и PowerShell | Запуск установщика от своего пользователя. |
| [MultiTool Desktop](https://multitool.works/) | Войдите в свой аккаунт и убедитесь, что в самом MultiTool отвечает выбранная модель. Держите приложение запущенным во время работы с Relay. |
| [Python для Windows](https://www.python.org/downloads/windows/) | 64-битный CPython 3.11–3.14 с pip. Установщик найдёт `python.exe` в `PATH` или поддерживаемую версию через `py.exe`. |
| [T3 Code Desktop](https://t3.codes/download) | Для работы в T3. OpenCode CLI для него установщик найдёт или скачает сам. |
| [OpenCode 2](https://opencode.ai/download) | Для работы напрямую в OpenCode. Можно использовать Desktop или CLI. |

Для моделей Relay достаточно входа в **MultiTool**. `opencode auth login` используется для других провайдеров, а T3 Connect — для удалённого доступа. Интеграция создаёт локальный ключ автоматически. На первой установке нужен интернет для MultiTool и, если подходящего CLI ещё нет, для загрузки OpenCode. [Локальный и удалённый режимы T3](https://t3.codes/docs)

## Установка одной командой

Скачайте ZIP репозитория и распакуйте его или клонируйте через Git. Для приватного репозитория потребуется доступ на GitHub. Откройте PowerShell в папке с `install.ps1`. Закройте T3 перед установкой.

**Для T3 Code**

```powershell
.\install.ps1 -T3
```

Установщик добавит провайдер в T3, OpenCode и MultiTool. Если OpenCode 2 CLI отсутствует, он скачает проверенный OpenCode 2.3.0 и установит его в каталог Relay. Перезапустите MultiTool, откройте локальный проект в T3 и выберите **MultiTool Relay (OpenCode) → MultiTool DeepSeek V4.1 Flash**. Выберите **Под контролем**, чтобы видеть запросы OpenCode на подтверждение. Диагностика — `.\install.ps1 -T3 -Doctor -Live`.

**Для OpenCode**

```powershell
.\install.ps1
```

Перезапустите MultiTool и откройте OpenCode. Выберите модель из группы **MultiTool Relay**. Диагностика — `.\install.ps1 -Doctor -Live`.

Если политика PowerShell запрещает скрипты, те же операции доступны через `python -B setup_global.py --t3` для T3 и `python -B setup_global.py` для OpenCode.

## Удаление одной командой

Закройте MultiTool, T3 и запущенные сессии OpenCode. Для полного удаления основной интеграции выполните:

```powershell
.\install.ps1 -Uninstall -Purge
```

Команда снимает регистрацию Relay в MultiTool, OpenCode и текущем профиле T3, удаляет каталог Relay, созданный локальный ключ, скачанный им CLI и резервные копии установщика. Приложения, чаты и проекты находятся за пределами этой операции.

Для временного отключения с возможностью переустановки с прежними лимитами используйте `.\install.ps1 -T3 -Uninstall`. Для отдельно установленного прямого адаптера есть [инструкция по ACP](ACP.md).

## Если T3 сообщает `This T3 home is unavailable`

Этот профиль уже использует другой процесс T3. Если вы запускали `t3 serve` вручную с тем же профилем, завершите его и снова откройте T3 Desktop. Для отдельного сервера используйте собственную папку через `--base-dir`. [Установка и запуск T3 Code](https://t3.codes/docs/install)

Если ошибка старого треда содержит `acpRegistry`, откройте выбор модели в этом треде и выберите **MultiTool Relay (OpenCode) → MultiTool DeepSeek V4.1 Flash**. При обновлении `-T3` отключает прежнюю стандартную запись ACP. Историю переносит T3 при смене провайдера. [Как T3 переносит контекст](https://t3.codes/docs/portable-handoffs)

[English README](README.md) · [Результаты проверок](VALIDATION.md) · [Журнал изменений](CHANGELOG.md)
