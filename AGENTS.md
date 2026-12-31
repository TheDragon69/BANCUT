# BANCUT documentation

Write **every commit** in both Russian and English, including documentation, fixes, merges and release commits. Put both translations on the first line, separated by ` / `. If there is a body, provide both languages there too. Use UTF-8 files with `git commit -F`. Read back the GitHub text after pushing. Release titles and notes must also be bilingual. Follow the [release procedure](MASTER.md#publishing-a-github-release) for every version.

Каждый коммит должен содержать русский и английский текст в первой строке и в описании, если оно есть. Используйте UTF-8 и проверяйте текст на GitHub. Название и описание релиза также пишите на обоих языках.

For every program update, update these three files in the same change.

- [MASTER.md](MASTER.md) is the single project record. Revise affected behavior, implementation status, decisions and roadmap. Add a dated history entry covering changes, migration needs, checks run and remaining limitations.
- [README.md](README.md) and [README.ru.md](README.ru.md) are the English and Russian GitHub guides. Keep installation, usage, limitations, links and release information equivalent. For internal changes, include a short accurate update in both guides without implying a new release.

Before finishing, check the guides against the code, verify links and commands, and distinguish unreleased changes from published packages. Keep planning and status in the master file.
