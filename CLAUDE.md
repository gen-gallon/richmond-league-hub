# Working on this repo

- **Docs ship with the change.** Any pull request that changes what the site does, its data, config or setup updates
  `README.md` in the same pull request, and this file if a rule here changes. Don't leave docs for a separate one.
- In the Claude project, update the project notes, project memory and any affected instructions in the same piece of work.
- Read `README.md` first: it covers the site tabs, data flow, config files, and privacy and attribution rules.
- Run `python -m pytest -q` before pushing. There is no CI on pull requests; tests run after merging to `main`.
