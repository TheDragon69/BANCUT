Version: 0.7.0

## Что нового

- При каждом запуске студия создаёт новый защищённый сеанс для доступа к проектам и видео.
- При экспорте видео удаляются исходные теги, включая автора и координаты, а также главы.
- Программа ограничивает доступ к своим локальным папкам и открывает медиафайлы через FFmpeg без сетевых протоколов.
- Загрузка копий через API, размер расшифровок и очередь задач ограничены, чтобы снизить риск нехватки места и памяти.
- В Linux исправлен запуск студии с защищённым сеансом и перетаскивание видео в окно.

## What’s New

- Each launch starts a private session for access to projects and videos.
- Video exports drop source tags, including author and location, along with chapters.
- BANCUT restricts access to its local folders and opens media in FFmpeg with network protocols disabled.
- Limits on API copies, transcript uploads and queued jobs reduce the risk of running out of disk space or memory.
- Fixed startup and video drag-and-drop in private desktop sessions on Linux.

[Русская инструкция](https://github.com/TheDragon69/BANCUT/blob/main/README.ru.md) | [English guide](https://github.com/TheDragon69/BANCUT/blob/main/README.md)
