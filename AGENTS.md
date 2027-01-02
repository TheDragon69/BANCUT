# BANCUT documentation

Write **every commit** in both Russian and English, including documentation, fixes, merges and release commits. Put both translations on the first line, separated by ` / `. If there is a body, provide both languages there too. Use UTF-8 files with `git commit -F`. Read back the GitHub text after pushing. Use only `BANCUT X.Y.Z` as the release title. Follow the [release procedure](MASTER.md#publishing-a-github-release) for every version.

Каждый коммит должен содержать русский и английский текст в первой строке и в описании, если оно есть. Используйте UTF-8 и проверяйте текст на GitHub. Название релиза — только `BANCUT X.Y.Z`. В описании сначала перечислите изменения на русском, затем на английском. В последней строке разместите ссылки на обе инструкции.

After every program change, compile a fresh `BANCUT.exe` in the project root before running or handing off the app. For frontend changes, rebuild `web/dist` first with `npm.cmd --prefix web run build`. Then run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows.ps1` and verify that the new executable launches.

После каждого изменения программы перед запуском или передачей приложения заново соберите `BANCUT.exe` в корне проекта. Если изменился интерфейс, сначала обновите `web/dist` командой `npm.cmd --prefix web run build`. Затем выполните `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows.ps1` и проверьте запуск нового файла.

For every program update, update these four files in the same change.

- [info.md](info.md) is the next release description. The owner alone sets `Version:`. Never fill, clear or change that line. For every actual product change, including design, additions, removals, fixes, performance and security, add or revise matching short Russian and English bullets under `## Что нового` and `## What’s New`. On the first product change after publication replace the published bullets. Otherwise keep all pending changes, combining related items. Describe only what changed for the user. Omit development workflow, collaboration, documentation-only edits, tests, installation, implementation details and plans. Keep the two guide links together on the last line, Russian first. Use [Publish.bat](Publish.bat) only when explicitly asked to publish.
- [MASTER.md](MASTER.md) is the single project record. Revise affected behavior, implementation status, decisions and roadmap. Add a dated history entry covering changes, migration needs, checks run and remaining limitations.
- [README.md](README.md) and [README.ru.md](README.ru.md) are the English and Russian GitHub guides. Keep installation, usage, limitations, links and release information equivalent. For internal changes, include a short accurate update in both guides without implying a new release.

Before finishing, check the guides against the code, verify links and commands, and distinguish unreleased changes from published packages. Keep planning and status in the master file.
