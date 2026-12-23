# AgenticProject

AgenticProject is a Python library for managing agentic projects, persisted to disk. A project holds two independent things:

- a spec and a dependency-ordered list of **tasks** (`project.json`, the original API);
- a **document chain**: prompt → PRD → functional documents (one per domain) and technical documents → user stories → code. Projects that need images, sounds, models or fonts add an **artistic branch**: PRD → art direction → inventory of assets → asset stories → delivered files.

The library runs no agent and calls no model. It stores documents and files, checks the links between them and tells which stories are ready. It generates no final asset, only placeholders. Orchestration and judging what texts mean happen elsewhere.

## Storage layout

Projects live under `<HOME>/AgenticProjects`, or under the directory given by the `AGENTIC_PROJECTS_PATH` environment variable when it is set.

```
<root>/
  {ProjectName}/
    spec.md          # project specification (Markdown)
    project.json     # project metadata, spec state and tasks (validated against a JSON schema)
    tasks/
      task_{N}.md    # content of task N (Markdown)
    prd.md           # needs
    fonctionnel/     # business rules
      index.md       # generated
      {domain}.md
      {domain}/      # a big domain may be split into several files
        index.md     # ordinary document: common context of the domain
        {name}.md
    technique/
      index.md       # generated
      technique.md   # the only one at first, split when it grows too long:
      {name}.md      # stack, donnees, api, structure (with conventions and tests)
    backlog/
      {domain}/{ID}.md
      archive/{ID}.md  # done stories put away
    matrice.json     # generated
    artistique/      # only with an artistic branch, like assets/
      index.md       # generated
      direction.md   # style guide
      references/    # reference images and sounds
      inventaire/{family}.md  # one file per family of assets
    backlog/artistique/ART-S01.md  # asset stories
    assets/
      manifeste.json # generated
      provisoires/   # generated placeholders
      en_attente/{ID}/  # delivered, not accepted yet
      {ID}/          # accepted: fiche.md and one file per variant
```

File and folder names are constants in `layout.py`. Everything from `prd.md` down is created on demand and never touches `project.json`.

## project.json

`project.json` must be validated against a JSON schema on every read and write.

| Property     | Type                          | Notes                                                    |
|--------------|-------------------------------|----------------------------------------------------------|
| `name`       | string                        | Project name                                             |
| `spec_state` | `NotCreated` \| `Draft` \| `Approved` | State of `spec.md`                                |
| `tasks`      | array of task                 | Ordered; a task's index is its `N`                       |

Each task has:

| Property     | Type                          | Notes                                                    |
|--------------|-------------------------------|----------------------------------------------------------|
| `name`       | string                        | Task name                                                |
| `state`      | string \| `Done`              | A string state is any non-`Done` state; `Done` is terminal |
| `depends_on` | array of integers             | Indexes of tasks this task depends on (dependency graph) |

### Dependency constraints

The dependency graph must be acyclic: there must be no loop in task dependencies (a task cannot depend on itself, directly or transitively). Creating a task that would introduce a cycle must raise an exception.

### Task availability

A task is **available** when it is not `Done` and every index in its `depends_on` refers to a task whose state is `Done`.

## Document chain: principles

1. **Markdown is the only source of truth.** Texts, statuses and links live in the `.md` files. `matrice.json`, `manifeste.json`, the placeholders and the generated `index.md` are disposable: rebuilt by the code, never read back.
2. **Links are identifiers, never paths.** Moving or renaming a file breaks nothing.
3. **An identifier is never renumbered nor reused.** An abandoned element stays in its file as `obsolete`; the API refuses a rewrite that drops one.
4. **A done story is never modified nor reopened.** A change leads to a new story.
5. **The control is deterministic code.** It checks links, not meaning.

## Document chain: formats

Each file starts with a YAML header (unknown keys are errors), managed by the library: a `body` passed to or returned by the API never contains it. Changing a header keeps the body byte for byte. Keys and statuses are in English, contents in the project's language.

| File | Header written by hand | Added by the library |
|---|---|---|
| `prd.md`, `technique/*.md` | `status` | `approved_body` |
| `artistique/direction.md` | `status` | `approved_body`, `approved_references` |
| `artistique/inventaire/*.md` | `status` | `approved_body`, `approved_needs`, `approved_rules` |
| `fonctionnel/**/*.md` | `domain`, `prefix`, `status` | `approved_body`, `approved_needs` |
| `backlog/**/*.md` | `id`, `title`, `kind`, `status`, `covers`, `removes`, `depends_on`, `touches`, optional `uses` | `started_rules`, `last_failure` |

Identifiers have at least two digits, zero-padded to two: `PRD-03` (need), `PROP-04` (rule), `ART-12` (asset), `PROP-S12` (story). A domain has one prefix of its own, whatever its number of files. Reserved: the prefixes `PRD`, `TECH` and `ART`, the domains `index`, `archive`, `technique` and `artistique`.

Needs and rules are single list items:

```markdown
- **PRD-03** [active]: Un joueur peut acheter une case libre.
- **PROP-04** [active] (PRD-03, PRD-04): Le loyer double si le propriétaire a tout le groupe.
  Indented lines belong to the element above.
```

- A line that looks like a definition but is malformed is an error with its file and line, never skipped: wrong bullet or status, one-digit number, indented definition, code block left open...
- An identifier cited elsewhere in the text defines nothing. Code blocks are ignored.

Story header:

```yaml
id: PROP-S12
title: Payer le loyer d'un groupe complet
kind: feature            # or technical, or asset
status: todo
covers: [PROP-04]        # active rules implemented
removes: []              # obsolete rules whose code is removed
depends_on: [PROP-S03]
touches: [donnees.md]    # technical documents concerned
uses: [ART-12]           # assets shown or played, left out when there are none
```

A `feature` story cites at least one rule in `covers` or `removes`; a `technical` one may cite none. A technical story that belongs to no functional domain goes to the domain `technique` and is numbered `TECH-S01`.

## Document chain: life cycle

- Needs and rules: `active` or `obsolete`.
- Documents: `draft` or `approved`. Writing a document through the API makes it a `draft`.
- Stories: `todo` → `in_progress` → `done`, or `in_progress` → `failed` → `todo`. `done` is final.

Order enforced by the API (`WorkflowError` otherwise). "Approved" means approved *and unchanged since*:

- writing or approving a functional or technical document requires an approved PRD;
- a story requires at least one technical document, and all of them approved;
- a `feature` story also requires all functional documents of its domain to be approved; the documents of the rules it cites in other domains count too, whatever its kind.

There is no "modified" status: changes are computed from fingerprints (short hashes).

- An element's fingerprint covers its text only, whitespace normalized: not its identifier, status or sources.
- `approve()` records the fingerprint of the body and, for a functional document, of the needs it cites. Approving again updates them.
- `story.start()` records the fingerprints of the rules in `covers`. `mark_as_done()` refuses if one has changed: call `fail()`, `reset()` and `start()` to work on the current version.
- An active rule is **covered** if an unfinished story cites it, or if a done story (archived or not) cites it with the current fingerprint.
- If a rule becomes obsolete under an unfinished story, move it from `covers` to `removes`: change `story.content` and `project.write()` it.

## Public API

Use properties wherever possible so client code stays Pythonic.

### Spec and tasks

| Call | Behavior |
|------|----------|
| `create_or_get_project(name) -> Project` | Create the project, or return the existing one |
| `project.create_specification(content: str)` | Create `spec.md`. If it already exists, throw an exception |
| `project.specification` | Spec content as `str`, or `None` if no spec exists |
| `project.approve_specification()` | Set `spec_state` to `Approved`. Raises `ValueError` if no spec exists |
| `project.lock()` | Context manager grouping several calls, see Concurrency |
| `project.create_task(content: str, depends_on: list[int])` | Create the next task, depending on the given indexes |
| `project.tasks` | All tasks |
| `project.available_tasks` | All available tasks (see above) |
| `task.change_state(state: str)` | Set a non-`Done` string state. Raises if the task is `Done` |
| `task.mark_as_done()` | Set the task state to `Done` |

### Document chain

Handles (`Document`, `UserStory`) hold no state: every access reads the disk again and validates what it reads.

| Call | Behavior |
|------|----------|
| `project.prd` | The PRD, or `None` |
| `project.write_prd(needs, *, title=None, sections=None)` | Create or rewrite the whole PRD, see Generated Markdown |
| `project.functional_docs`, `project.technical_docs` | Documents, without the generated indexes |
| `project.write_functional_doc(domain, prefix, rules, name=None, *, title=None, sections=None)` | Write `{domain}.md`, or `{domain}/{name}.md` when `name` is given. Without a name, a domain that is only a folder gets its `index.md` |
| `project.write_technical_doc(name, content, *, title=None)` | Write `technique/{name}.md` |
| `doc.update(elements) -> list[str]` | PRD and functional documents: change or add some elements, leave the rest byte for byte, return their identifiers |
| `doc.body`, `doc.title`, `doc.status`, `doc.path` | Content and header. Functional documents also have `domain`, `prefix` and `rules` |
| `doc.is_approved` | Whether the approval still holds; `doc.status` is only what the header says |
| `doc.approve()` | Raises `DocumentFormatError` if the document is malformed, `UnknownIdentifierError` if it cites unknown needs |
| `project.needs`, `project.rules` | Elements with `id`, `status`, `text`, `file`, `line`, `fingerprint`, and `sources` for rules |
| `project.next_id(prefix)` | Next number for `"PRD"`, `"PROP"` or `"PROP-S"`, counting obsolete, archived, malformed and merely cited identifiers |
| `project.create_story(domain, title, body, covers=(), *, removes, depends_on, touches, kind="feature", criteria=(), notes=None, out_of_scope=None, uses=())` | Number and create a story, with its acceptance criteria and technical notes |
| `project.stories`, `project.story(id)` | Stories, archived ones included |
| `project.available_stories` | `todo` stories whose dependencies are all `done` |
| `story.start()`, `.fail(reason)`, `.reset()`, `.mark_as_done()` | Life cycle. `start()` requires all dependencies to be done |
| `story.archive()` | Move a done story to `backlog/archive/`, content unchanged |
| `story.context()` | Markdown for the developer agent: the story, the functional documents of its domain without obsolete elements, the technical documents. Also quotes the rules of `removes`, the documents of rules cited from other domains and the last failure |
| `project.check(stage="all")` | List of `CheckProblem`, see below |
| `project.matrix()` | Needs with their rules; rules with their stories and coverage |
| `project.write_matrix()` | Regenerate `matrice.json`, the indexes and, with an artistic branch, the manifest and its placeholders |
| `project.impact(id)` | `documents`, `rules`, `stories` and, with an artistic branch, `assets` that depend on a need, a rule or an asset, directly or not |

### Objects

Nine classes hold the contents of the files. They are plain values: changing one changes no file until `project.write()`.

| Class | Fields |
|---|---|
| `PrdDoc` | `problem`, `users`, `needs`, `out_of_scope`, `constraints`, `success_criteria`, optional `art_direction` |
| `FunctionalDoc` | `domain`, `prefix`, `context`, `journey`, `rules`, `error_cases`, `out_of_scope`; `name` for a file of a split domain |
| `TechnicalDoc` | `stack`, `data_model`, `api`, `structure`, `conventions`, `tests`, `decisions`, all optional; `name` of the file, `technique` by default |
| `StoryDoc` | `domain`, `title`, `sentence`, `criteria`, `notes`, optional `out_of_scope`; `kind`, `covers`, `removes`, `depends_on`, `touches`, `uses`, `id` |
| `ArtDirectionDoc` | `mood`, `references`, `palette`, `shapes`, `lighting`, `typography`, `animation`, `sound`, `generation`, `forbidden`, all optional |
| `AssetDoc` | `name` of the file, `assets` |
| `Need` | text, `id`, `status` |
| `Rule` | text, `id`, `status`, `sources` |
| `Asset` | text, `id`, `status`, `sources`, `spec` |

The documents also have a `status`, and a `title` when it is not in the header. `other` holds the sections that the class does not know, by heading.

| Call | Behavior |
|------|----------|
| `obj.to_markdown()` | Text of the whole file, header included. For `Need`, `Rule` and `Asset`, their definition |
| `Class.from_markdown(text)` | The reverse. Raises `DocumentFormatError` if the text is malformed |
| `project.write(obj)` | Save the object and return its handle. A document is created or replaced and becomes a draft. A `StoryDoc` without `id` is created, with an `id` it replaces a story that is `todo` or `failed` |
| `doc.content`, `story.content` | The object read from the file, ready to be changed and written |

```python
project.write(PrdDoc(
    problem="...", users={"Joueur": "Joue une partie."},
    needs={"Propriétés": [Need("Un joueur peut acheter une case libre.")]},
    out_of_scope=["Jeu en ligne"], constraints=[], success_criteria=["..."],
)).approve()

prd = project.prd.content
prd.constraints = ["Navigateur"]
project.write(prd)
```

- `project.write()` refuses a missing section; give `[]` when there is nothing to say. `None` means that the file has no such section.
- `status` is ignored by `project.write()`: it only changes through `approve()`, `start()` and so on.
- Without a project, `to_markdown()` numbers new elements after the identifiers of the object alone. `project.write()` counts the whole project.
- Lines of a file that fit in no field go to `unplaced`, and `to_markdown()` then refuses to drop them.
- The ticks of a story's criteria are not kept: a rewritten story starts over.

### Generated Markdown

The other writing functions, shortcuts for the same files, take lists and dictionaries, and the library generates the Markdown. The order is always the insertion order.

The fields of the objects accept the same values.

**Elements** (`needs`, `rules`, `assets`, `update()`) are either:

- a dictionary from identifier to element;
- a list of new elements, which get the next free identifiers.

An element is a text, a dictionary with `text`, `status`, `sources` for a rule or an asset and `spec` for an asset, or a complete `Need`, `Rule` or `Asset`. With a text or a dictionary, what is not given is kept from the element that already has this identifier, wherever it is in the project; otherwise the status is `active`, and a rule without `sources` is refused. In the `write_*` functions, a key that is no identifier is a heading grouping the elements under it; `""` groups those without heading.

**Content** (`sections`, technical documents, story `body` and `notes`) is a text written as is, a list (bullets) or a dictionary from heading to content, `""` being the text above the first heading.

```python
project.write_prd(
    {"Propriétés": {"PRD-01": "Un joueur peut acheter une case libre."},
     "Prison": ["Un joueur peut aller en prison."]},       # becomes PRD-02
    sections={"Problème": "...", "Hors périmètre": ["Jeu en ligne"]},
).approve()
doc = project.write_functional_doc(
    "proprietes", "PROP",
    [{"text": "Le loyer double.", "sources": ["PRD-01"]}],  # becomes PROP-01
)
doc.update({"PROP-01": "Le loyer triple."})                 # keeps status and sources
doc.approve()
project.write_technical_doc("stack", {"Langage": "Python", "Base": ["SQLite"]}).approve()
project.create_story("proprietes", "Payer le loyer", "En tant que joueur, je ...",
                     covers=["PROP-01"], criteria=["Le loyer payé est triplé."])
doc.update({"PROP-01": {"status": "obsolete"}})             # keeps text and sources
```

- `write_*` replaces the whole document: sections that are not given again are gone. Use `update()` to change a few elements.
- A string in place of the elements or content is the complete Markdown body, written byte for byte.
- `title` defaults to the project, domain or file name. The headings of each kind of file are constants in `layout.py`.
- What is generated is read back before it is written: a text that would break the document (code block left open, hidden definition) is refused.

### Notes

Stories use lowercase statuses: compare with `story.is_done`, not with the exported `DONE`, which is the `Done` state of tasks.

`from agentic_project import *` is used by clients: add to `__all__` only what is useful, under unambiguous names.

## Control

`check()` writes nothing, reports everything at once (errors first) and returns objects with `severity`, `code`, `id`, `file`, `line` and `message`. `stage` limits it to what must already exist: `prd`, `functional` (PRD, functional and technical documents, needs → rules), `art` (the same with the art direction and the inventories) or `all`. The artistic branch has its own codes, listed in its section.

| Error code | Meaning |
|---|---|
| `malformed-file`, `malformed-header`, `malformed-item`, `unclosed-code-block`, `unknown-status` | Unreadable file, header or line |
| `duplicate-id` | Identifier defined twice in the project |
| `prefix-conflict` | Domain with two prefixes, or prefix shared by two domains |
| `missing-document` | No PRD, or no technical document from the `functional` stage on |
| `unknown-id`, `wrong-link-type` | Link to nothing, or to the wrong kind of element |
| `modified-after-approval`, `need-changed` | Approval that no longer holds |
| `need-without-rule` | Active need served by no active rule |
| `rule-without-source`, `rule-without-active-source` | Rule serving no need, or active rule serving only obsolete ones |
| `rule-without-story` | Active rule covered by no story |
| `stale-rule` | Rule implemented only in a former version |
| `rule-not-removed` | Obsolete rule already implemented, that no story removes |
| `reactivated-rule` | Rule active again after a done story removed it: it needs a new identifier |
| `feature-without-rule` | `feature` story citing no rule |
| `covers-obsolete-rule`, `removes-active-rule` | Unfinished story contradicting a rule's status |
| `unknown-dependency`, `dependency-cycle` | Broken story dependencies |

| Warning code | Meaning |
|---|---|
| `partly-obsolete-sources` | Active rule with some obsolete needs |
| `foreign-prefix` | Rule whose prefix is not its file's |
| `unknown-document` | `touches` of an unfinished story naming no technical document |
| `large-rule` | Rule cited by more than 5 stories |
| `large-document` | Functional file with more than 20 active rules |
| `technical-story` | Lists each `technical` story, so that it hides no invention |

`matrice.json` is sorted and contains no date or file path: splitting a domain into several files gives the same bytes. Coverage is `covered`, `uncovered`, `stale` or `reactivated` for an active rule, `obsolete` or `unremoved` for an obsolete one. `matrix()`, `write_matrix()` and `impact()` raise `DocumentFormatError` on a malformed project rather than hide elements.

## Artistic branch

Optional. It is active if the PRD has a section "Intention artistique" (`PrdDoc.art_direction`) or if `artistique/` exists. Otherwise a project has the same controls, the same `matrice.json` and no additional folder.

Principles added to the five above:

1. **The application only knows identifiers.** It asks the manifest for `ART-12`, never for a file name, so that developers do not wait for the assets.
2. **Only an accepted asset replaces the former one.** Files under review never reach the manifest.
3. **The library measures, it does not judge.** Beauty, consistency of style and sound quality belong to a reviewer.

**The approval of `direction.md` and of its references is the moment planned for a human validation, before the assets are produced in series.** The library cannot tell who calls `approve()`: the orchestrator must ask a person.

### Inventory

```markdown
- **ART-12** [active] (PROP-01, PRD-04): Pion du joueur, vu de dessus.
  - type: image
  - format: png
  - size: 256x64
  - grid: 4x1
  - alpha: true
  - variants: rouge, bleu
```

Same syntax as rules. An asset cites at least one rule or need. The indented `- key: value` lines are its **specification**; an unknown key or a wrong value is an error with its line. The fingerprint covers the text and the specification.

| Type | Formats | Own keys |
|---|---|---|
| `image` | png, jpg, webp, svg | `size` (of the file, at most 16384 a side), `grid` (columns x rows, must divide the size), `alpha` |
| `sound`, `music` | wav, ogg, mp3 | `duration` (minimum-maximum in seconds, at most 3600), `loop` |
| `model` | glb | `max_triangles` |
| `font` | ttf, otf, woff2 | |

`type` and `format` are required. `max_kb` (of 1024 bytes) and `variants` apply to every type. With `variants`, one file per variant. `loop` is an instruction passed on to the generator and to the application, never measured. In Python, `asset.spec` holds typed values (`(256, 64)`, `True`, `("rouge", "bleu")`); typed values and texts are both accepted. A `spec` given to `update()` replaces the whole specification.

### Stories and order

- An `asset` story (domain `artistique`, `ART-S01`) cites in `covers` at least one asset and only assets. It has no `removes` and no `uses`.
- `feature` and `technical` stories cite in `uses` the assets that their code shows or plays, and in `removes` the obsolete assets whose use they remove, never an asset in `covers`.
- Writing or approving the direction requires an approved PRD. Writing or approving an inventory also requires an approved direction, and approving it the approval of the functional documents of the rules it cites.
- An asset story requires an approved direction, approved inventories for its assets and approved technical documents. A story with assets in `uses` or `removes` requires their inventories to be approved.
- The approval of the direction covers its body and each file of `references/` (hidden files are ignored). The approval of an inventory covers the needs and rules it cites.

### Delivery and acceptance

1. `project.deliver_asset()` requires exactly one asset story `in_progress` covering the asset, started on its current version. It raises `AssetRejectedError`, with every reason in `reasons`, or copies the files to `en_attente/{ID}/`. Delivering again replaces the pending files.
2. A reviewer looks at `asset.pending_files`.
3. `story.mark_as_done()` requires, for each asset of `covers`, a pending delivery of this story that respects the current specification and was made for the current direction. It copies the files, sets the story to `done`, then empties the pending folder. After an interruption, call it again.
4. `story.fail()` keeps the pending files for the next agent, and `story.context()` gives their paths. They stay deliverable as they are after `reset()` and `start()`: always review before `mark_as_done()`.

`fiche.md` keeps `id`, `story`, `files` (name and SHA-256 per variant), `properties` (the specification as delivered), `spec` and `direction` (fingerprints at the time of the delivery), `origin` (`generated`, `made`, `licensed`), `license`, optional `tool`, `model` and `seed`, and the prompt or notes as its body.

When the text of the direction changes, each accepted asset gets a warning, until a new asset story covers it or `asset.confirm_direction()` is called after a review. A replaced reference voids the approval of the direction, but does not question accepted assets.

Files are untrusted: at most 128 MB, read with the standard library, content checked against the format, truncated files refused. An SVG with a DOCTYPE, a script or an external link is refused, and so is a GLB that refers to another file. `alpha` in an svg and `duration` in an mp3 are not measured: `unchecked-property` says so.

### Manifest

```json
{"ART-12": {"type": "image", "files": {"bleu": "ART-12/bleu.png", "rouge": "ART-12/rouge.png"},
            "size": [256, 64], "grid": [4, 1], "placeholder": false}}
```

- Paths are relative to the manifest. Without variants, the only key of `files` is `default`.
- It holds the active assets, and the obsolete ones that a done story uses, until a removal story is **done** (`asset-not-removed` goes away as soon as this story exists).
- It describes the file that is served: after a change of specification, the former size, grid and variants stay until the new files are accepted.
- An asset or a new variant without accepted file points to a placeholder, and `placeholder` is then `true`. Its format may differ from the final one: PNG of one colour, silent WAV, GLB cube. A font has none and its `files` is empty.
- `write_matrix()` and `export_assets()` regenerate it; accepting an asset does not.

### API

| Call | Behavior |
|---|---|
| `project.art_direction`, `project.write_art_direction(content, *, title=None)` | Read (or `None`), create or rewrite the direction |
| `project.asset_docs`, `project.write_asset_doc(name, assets, *, title=None, sections=None)` | Inventories, with `doc.assets` and `doc.update()` |
| `project.assets`, `project.asset(id)` | `Asset` objects, with the members below |
| `project.deliver_asset(id, files, *, origin, license, tool=None, model=None, seed=None, prompt=None)` | `files` is a path, or a dictionary from variant to path |
| `asset.pending_files`, `asset.files` | Paths by variant, empty if there are none |
| `asset.record` | Content of `fiche.md` of the accepted files, or `None` |
| `asset.confirm_direction()` | Record, after a review, that the accepted files suit the current direction |
| `project.export_assets(destination)` | Copy an up-to-date manifest and its files to the application. Deletes only files cited by the manifest that was there. Refuses altered files |

```python
project.write(ArtDirectionDoc(mood="Jouet en bois.", palette=["rouge #c0392b"])).approve()  # a person decides
project.write_asset_doc("pions", [{
    "text": "Pion du joueur, vu de dessus.", "sources": ["PROP-01"],
    "spec": {"type": "image", "format": "png", "size": (256, 64), "variants": ["rouge", "bleu"]},
}]).approve()
story = project.create_story("artistique", "Dessiner les pions", "...", ["ART-01"], kind="asset")
story.start()
project.deliver_asset("ART-01", {"rouge": "/tmp/r.png", "bleu": "/tmp/b.png"},
                      origin="generated", license="CC0", tool="...")
story.mark_as_done()  # after a review of project.asset("ART-01").pending_files
project.export_assets("../jeu/assets")
```

### Control

| Error code | Meaning |
|---|---|
| `missing-document` | No direction or no inventory although the branch is active |
| `reference-changed`, `rule-changed` | Approval that no longer holds, besides `modified-after-approval` and `need-changed` |
| `asset-without-source`, `asset-without-active-source` | Asset serving nothing, or active asset serving only obsolete elements |
| `asset-without-story`, `stale-asset` | Active asset that no story makes, or made only in a former version |
| `asset-not-removed` | Obsolete asset used by a done story, that no story removes |
| `reactivated-asset` | Asset active again after a done story removed it: it needs a new identifier |
| `covers-obsolete-asset`, `uses-obsolete-asset`, `removes-active-asset` | Unfinished story contradicting an asset's status |
| `asset-story-without-asset`, `asset-story-links` | Asset story citing no asset, or having `removes` or `uses`. A rule in its `covers`, or an asset in the `covers` of another story, is a `wrong-link-type` |
| `asset-file-missing`, `asset-file-modified` | Accepted file or record missing, or file changed since its acceptance |
| `unfinished-acceptance` | Files installed by a story that is not done: call `mark_as_done()` again |

| Warning code | Meaning |
|---|---|
| `unused-asset` | Active asset that no story cites in `uses` |
| `outdated-direction` | Asset made for a former version of the direction |
| `unchecked-property` | Property asked for, that this format does not let measure |
| `partly-obsolete-sources` | Active asset with some obsolete sources |
| `large-document` | Inventory with more than 40 active assets |

With an active branch, the matrix has a key `assets` (`status`, `sources`, `coverage`, `stories`, `used_by`, `removed_by`). The `matrix` command also lists the **active rules without asset**. This is no problem in itself, but it is where a reviewer looks for something forgotten.

## Command line

```
python -m agentic_project check  <project> [--stage prd|functional|art|all] [--json]
python -m agentic_project matrix <project>        # writes matrice.json and the indexes, prints a table
python -m agentic_project impact <project> <ID>
```

`matrix` also writes the manifest of the assets and its placeholders when there is an artistic branch.

Exit codes: 0 without errors (warnings allowed), 1 if the project has errors, 2 for a wrong command, an unknown project or an unknown identifier. No command ever creates a project.

## Persistence rule

Every modification must be written to the persisted files (`project.json`, `spec.md`, `tasks/task_{N}.md`, or the Markdown files of the document chain) immediately, with `write_atomic`. In-memory state must never diverge from disk.

## Concurrency

Each project has one lock, shared by the threads and processes of a machine (`locking.py`). Every call that writes, or that reads several files, holds it: parallel calls never lose a change, give the same identifier twice, or see a half-done operation. Projects do not block each other. The operating system frees the lock if its owner dies.

A new method that reads then writes, or reads several files, must be decorated with `@locked`. The same thread can take the lock again, so locked methods can call each other.

What a single call cannot protect:

- **A write based on an earlier read** must be grouped by the caller:

  ```python
  with project.lock():
      need = next(n for n in project.needs if n.id == "PRD-01")
      project.prd.update({"PRD-01": need.text + " ..."})
  ```

  Adding elements with `project.prd.update(["..."])` is a single call, numbering included, and needs no lock.

- **Two workers picking the same story**: `start()` succeeds for one and raises `WorkflowError` for the others, which should pick another story.
- **Files edited directly**, without the API, ignore the lock.

Hold `lock()` for the time of a few calls, never while an agent works, and never across an `await`: coroutines of one thread count as the same owner. On Linux and macOS the lock is taken on the project's folder and leaves no file; on Windows it uses a `.lock` file in it. It does not protect a network folder used from several machines.

## Code map

| Module | Role |
|---|---|
| `project.py`, `task.py`, `storage.py` | `Project` facade, tasks, `project.json` validation and atomic writes |
| `layout.py`, `identifiers.py`, `headers.py` | File names, identifier syntax, allowed header keys and values |
| `front_matter.py`, `items.py`, `snapshot.py` | Reading: YAML header, needs and rules, whole project |
| `approval.py`, `documents.py` | Fingerprints and approval, documents |
| `markdown.py`, `elements.py`, `composition.py` | Markdown generator, needs and rules given as Python values, whole bodies |
| `objects.py`, `sections.py`, `writing.py` | Classes for the contents of files, reading a body back into fields, `project.write()` |
| `stories.py`, `story_writing.py`, `context.py` | Story life cycle, creation and rewriting, text for the developer agent |
| `coverage.py`, `matrix.py`, `asset_matrix.py` | Coverage, matrix and impact, assets in the matrix |
| `check.py`, `art_check.py`, `link_check.py`, `problems.py` | Control, control of the artistic branch, links, problem objects |
| `branch.py`, `art_project.py`, `project_asset.py` | Whether there is an artistic branch, its part of `Project`, assets with their files |
| `art_objects.py`, `art_documents.py`, `specification.py` | Art direction and inventories, specification of an asset |
| `story_links.py`, `asset_context.py` | What a story may cite, assets in the text for agents |
| `delivery.py`, `acceptance.py`, `records.py`, `verification.py` | Delivery, acceptance, `fiche.md`, files against their specification |
| `formats/` | Reading of image, sound, model and font files |
| `manifest.py`, `placeholders.py` | Manifest and export, generated placeholders |
| `locking.py` | Lock between threads and processes |
| `cli.py`, `__main__.py` | Command line |

Run the tests with `pip install -e ".[test]" && pytest`. CI covers Python 3.10 to 3.13. Runtime dependencies: `jsonschema` and `PyYAML` (`safe_load` only).
