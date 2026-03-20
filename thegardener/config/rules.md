# TheGardener Routing Rules

## Task Classification Rules

Routing table is built dynamically from skill frontmatter `tags` and `description`:

| Skill | Frontmatter Tags | Routing Keywords |
|-------|-----------------|------------------|
| obsidian | [obsidian, notes, bookmarks] | obsidian, bookmark, note, vault |
| gsd-2 | [dev, github, fix] | fix, bug, issue, resolve, patch |
| roadmap | [planning, features] | roadmap, plan, feature, milestone |
| web-extract | [scraping, content] | extract, article, scrape, fetch |
| dashboard | [visualization, metrics] | dashboard, chart, metrics, visualize |
| gh-cli | [github, repo] | pr, repo, workflow, git, branch |
| teach-agent | [learning, skills] | teach, learn, new skill, create skill |

Add new skill → automatically routable (no code changes needed).

## Decision Framework

| Input Keywords | Route To | Priority |
|---------------|----------|----------|
| obsidian, bookmark, note | obsidian | high |
| fix, bug, issue, resolve | gsd-2 | high |
| roadmap, plan, feature | gsd-2 | medium |
| extract, article, scrape | teach-agent → new skill | medium |
| dashboard, chart, metrics | openui-dashboard | high |
| pr, repo, workflow | gh-cli | high |
| teach, learn, new skill | teach-agent | high |
| [unknown] | teach-agent → new skill | low |

## Keyword Matching Rules

1. **Exact match** on skill name → route directly
2. **Tag match** → route to matching skill
3. **Description keyword** → route to best match
4. **No match** → route to teach-agent for skill creation

## Priority Levels

- **high** - Direct skill routing, immediate execution
- **medium** - Contextual routing, may require clarification
- **low** - Unknown tasks, requires skill creation

## Signal Source Routing

```python
SOURCE_ROUTING = {
    "github": {
        "issue": ["gsd-2", "gh-cli"],
        "pr": ["gh-cli"],
        "project_card": ["gsd-2"]
    },
    "whatsapp": {
        "message": ["classifier"],  # Route based on content
        "command": ["thegardener"]  # Direct command
    },
    "cli": {
        "command": ["thegardener"]
    }
}
```
