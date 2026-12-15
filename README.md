<div align="center">

# xtr-dependency-injection

**A bundle and kernel layer for Python, compiled to a wireup container.**

<img alt="python 3.14+" src="https://img.shields.io/badge/python-%E2%89%A5%203.14-3776AB?logo=python&logoColor=white">
<img alt="core dependencies: 2" src="https://img.shields.io/badge/core%20deps-2-3FB950">
<img alt="typed" src="https://img.shields.io/badge/typed-ty%20%2B%20basedpyright-1f6feb">
<img alt="license MIT" src="https://img.shields.io/badge/license-MIT-blue">

</div>

---

## Why?

Every library that wants to live in a container ends up shipping its own service-factory
helper, its own "import this before building the container" rule, and its own way of asking
whether a peer is there. The application then glues five of them together by hand.

This package gives each library one integration seam: **each library ships one bundle, the
application lists the bundles it wants, and everything else is one line.** It is not a
container: [wireup](https://github.com/maldoinc/wireup) is. This package decides *what* goes
into wireup, in *which order*, *for which environment*, and runs the lifecycle around it.

The runtime surface is a small Python API — `Bundle`, `ContainerBuilder`, `Definition`,
`ServiceConfigurator`, `PassStage`, `@autoconfigure`, `@as_decorator`, `@required_bundle`.
The engine is hidden behind `ContainerInterface` — the application, and every library that
ships a bundle, never imports wireup.

- 🐍 **Python-first configuration** — typed config objects and `@configure` functions, no files.
- 📜 **Listed and required** — the application lists root bundles in `<package>/config/bundles.py`; required peers arrive through `@required_bundle`.
- 🌗 **Per environment** — `@when("prod")` on anything scanned, or a `config/packages/<env>/` folder imported only there; a bundle activated only for `dev` never runs elsewhere.
- 🧱 **Per kernel** — two kernels in one process share no container, no registry, no import side effect.
- 🔍 **Explainable** — every bundle, config step and override is recorded, and printable.
- 🪶 **Two dependencies** — `wireup` and `xtr-service-contracts`.

```python
kernel = Kernel(__package__)  # in app/kernel.py
```

## Install

```sh
uv add xtr-dependency-injection
```

An application installs it itself. A library that ships a bundle does not depend on it: it lists
the container in its dev group, for its tests — and `xtr-service-contracts` too when only the
bundle imports that, since the container brings it along:

```toml
[dependency-groups]
dev = [
    "xtr-dependency-injection>=7.0,<8",
    "xtr-service-contracts>=7.0,<8",
]
```

`bundle/`, and every module that imports the container — the console commands a bundle loads,
say — stay out of what `import acme_mail` imports, so the library imports and works with the
container absent. The library advertises its bundle under the entry point (see
[Advertising a bundle](#advertising-a-bundle)), and the bundle is used once the application
installs the container beside it: `uv add acme-mail xtr-dependency-injection`. An extra is only
for a third-party backend — never for the container, nor for another xtr package.

Serving an application over HTTP takes the `fastapi` extra, which pulls in the web framework
so the injection markers double as its dependency declarations (see [FastAPI](#fastapi)):

```sh
uv add "xtr-dependency-injection[fastapi]"
```

## The golden path

An application once the xtr libraries ship their bundles. Root bundles are listed in
`app/config/bundles.py`; clock, logging and console arrive because the messenger bundle requires them.

```python
# app/kernel.py
from xtr_dependency_injection import Kernel

kernel = Kernel(__package__)  # does no work; env from APP_ENV (default "dev"), debug from APP_DEBUG
```

```python
# app/config/bundles.py
from xtr_messenger.bundle import MessengerBundle

BUNDLES = {MessengerBundle: {"all": True}}
```

```python
# app/__main__.py
# async def console(application: Injected[Application]) -> int
from xtr_console.bundle import console

from app.kernel import kernel

raise SystemExit(kernel.run(console))
```

```python
# app/config/packages/messenger.py
from dataclasses import replace

from xtr_dependency_injection import configure, env
from xtr_messenger import MessageBusConfig, TransportConfig

from app.billing.messages import IssueInvoice


@configure
def messenger(config: MessageBusConfig) -> MessageBusConfig:
    return replace(
        config,
        transports={"async": TransportConfig(env("MESSENGER_DSN"))},
        routing={IssueInvoice: "async"},
    )
```

```python
# app/billing/services.py
from xtr_dependency_injection import as_service


@as_service
class InvoiceRepository:
    def __init__(self, session: Session) -> None: ...
```

```python
# app/boot.py
from xtr_dependency_injection import Injected, on_boot


@on_boot
async def warm_cache(cache: Injected[Cache]) -> None: ...
```

That is the whole application. Other entry points use the same kernel:

```python
# HTTP: one call serves the app from the kernel — see the FastAPI section below
from xtr_http_kernel import setup

app = FastAPI()
setup(app, kernel)  # attaches the container and runs boot hooks in the app's lifespan

# a script or a worker
async with await kernel.boot() as booted:
    invoices = await booted.container.get(InvoiceRepository)
```

The web entry point lives in [xtr-http-kernel](../xtr-http-kernel); this package only carries
the markers and the seam it builds on. See [FastAPI](#fastapi) for what the markers do in a
route.

`build()` compiles; `boot()` also runs every bundle's `boot()` and the application's
`@on_boot` hooks; `run(main)` boots, calls `main` with its `Injected[...]` parameters filled,
shuts down, and returns `main`'s exit code. A `Kernel` is a recipe: every `build()` is
independent.

| Argument | Default | Meaning |
|---|---|---|
| `package` | — | The application package, scanned recursively: `__package__` in its own `kernel.py`, a dotted name, or the module. `None` or `""` — a `kernel.py` run as a script, outside any package — raises `InvalidArgumentError` |
| `env` / `debug` | `APP_ENV` or `"dev"` / `APP_DEBUG` or on for `"dev"` / `"test"` | The environment built for |
| `name` | last component of `package` | The application's name |
| `bundles` | `<package>.config.bundles.BUNDLES` when defined — else `<package>.bundles.BUNDLES`, the earlier layout — else `{}` | Root bundle classes mapped to per-environment activity flags |
| `resources` | `(package,)` | What to scan instead of `package` |
| `exclude` | `()` | `fnmatch` patterns of modules never imported, added to `DEFAULT_EXCLUDES`. One starting with `.` is relative to `package` — `".web.app"` is `"<package>.web.app"` — even when `resources` names other modules |
| `default_excludes` | `True` | `False` drops `DEFAULT_EXCLUDES`, leaving `exclude` alone |
| `allowed_envs` | `None` | Refuse any other environment, and any environment folder named after another |
| `concurrent_scoped_access` | `True` | Two tasks of one unit asking for the same scoped service get one instance. `False` drops the lock that guarantees it, for a unit that never overlaps its own work |

The kernel's `package` property is the dotted package (a module given is known by its
`__name__`), and so are `KernelInterface.package` and the `kernel.package` parameter.

### Wiring bundles

An application lists root bundles in `<package>/config/bundles.py` (an application laid out
before the list joined its configuration keeps it at `<package>/bundles.py`, which is read when the
first is absent). Each maps a class to per-env
activity flags: `{"all": True}` for every environment, `{"dev": True, "test": True}` when you
want that bundle only in development. **Installing a package does not activate a bundle**:
nothing is discovered. If a bundle should be active, list it — or make another active bundle
require it. `debug:bundles` names the installed bundles that are neither (see
[Advertising a bundle](#advertising-a-bundle)), and each xtr package's README says, under
*Use in an application*, exactly what adding it to an application takes.

```python
# app/config/bundles.py
from acme_debug.bundle import DebugBundle
from acme_mail.bundle import MailBundle

BUNDLES = {
    MailBundle: {"all": True},
    DebugBundle: {"dev": True, "test": True},
}
```

A bundle for development only is imported and listed like any other, flagged for the
environments it runs in — `DebugBundle` above. A deployment that does not install its package
still loads the list: when an import of a package that is not installed fails it, the kernel
imports the list again with that package stood in for. In an environment where the bundle is
not active it is never needed: the report shows it `env_disabled`, under the `"module:Class"` it
was imported as. Where its flags make it active, the build stops with `MissingBundleError`,
naming it — so a bundle listed `{"all": True}` whose package is missing, a misspelt import
say, fails everywhere. Only the list's own imports are stood in for: an application module, or
one of an installed package, that needs the missing package still fails to import, and a module
missing from the application or from an installed package is a `ResourceImportError`.

A bundle declares peers with the repeatable `@required_bundle` decorator. Required bundles
are pulled in recursively; a required class
inherits the requirer's activity in each environment — over the flags the application listed
it with. A string `"module:Class"` target is
imported lazily by the resolver, and with `ignore_on_invalid=True` is skipped silently when
its module is not installed.

```python
from xtr_dependency_injection import required_bundle
from acme_logging.bundle import LoggingBundle


@required_bundle(LoggingBundle)
@required_bundle("acme_metrics.bundle:MetricsBundle", ignore_on_invalid=True)
@as_bundle("mail", config=MailConfig)
class MailBundle(Bundle[MailConfig]): ...
```

A declared peer is forced active wherever its requirer is, so declare an optional one only when
activating it for an application that merely installed its package is harmless — a metrics
exporter with nothing to export until asked, say. Otherwise declare nothing, and wire what needs
the peer only when [`bundle_active(builder, name)`](#helpers-for-bundles) says the application
activated it.

The kernel bundle is always first, always active. Bundles are otherwise ordered by
`@required_bundle` topologically (a required bundle boots before its requirer), with ties
broken by name.

## Bundles for library authors

A bundle is the integration, never the library: the library keeps working without a container,
and does not depend on one (see [Install](#install)).

```python
# acme_mail/bundle/mail_bundle.py
from dataclasses import dataclass

from xtr_dependency_injection import (
    Bundle,
    ContainerBuilder,
    ServiceConfigurator,
    as_bundle,
)


@dataclass(frozen=True)
class MailConfig:
    host: str = "localhost"


@as_bundle("mail", config=MailConfig)
class MailBundle(Bundle[MailConfig]):
    def load_extension(
        self,
        config: MailConfig,
        services: ServiceConfigurator,
        builder: ContainerBuilder,
    ) -> None:
        _ = services.set(Mailer).set_argument("host", config.host)
        services.alias(MailerInterface, Mailer)
```

A bundle hands its config to a service with `set_argument(name, value)`: the value stays on the
definition, `debug:container` shows it, and an `env()` placeholder or `%name%` reference in it
is resolved when the service is built. A factory injecting the config type works too.

`@as_bundle(name, *, config=NoConfig, resources=())`:

- `name` is reserved: no two bundles may share it. `"kernel"` is the core bundle's.
- `config` is a config class buildable with no arguments; omit for `NoConfig` (nothing to
  configure).
- `resources` are scanned like the application. A bundle whose only job is to contribute
  commands or handlers is an empty class with `resources=("acme_tools.commands",)`.

The hooks, all optional, run in dependency order:

| Hook | Runs during | Purpose |
|---|---|---|
| `build(builder)` | prepare | Compile-time wiring: compiler passes, autoconfiguration, kernel parameters |
| `prepend_extension(builder)` | merge pass | Adjust other bundles' configs, using `builder.prepend_extension_config` |
| `load_extension(config, services, builder)` | merge pass | Define services with `services.set` / `services.instance` / `services.alias` / `services.load` |
| `process(builder)` | `BEFORE_OPTIMIZATION`, -10000 | See and adjust every definition after every bundle has loaded — a bundle overriding it is a compiler pass |
| `async boot()` | after compile | Async I/O and handler binding — `self.container` is set |
| `async shutdown()` | reverse order | Async cleanup — `self.container` is still set |

In `boot` and `shutdown` the bundle reads the container from `self.container` — a
`ContainerInterface`, set by the kernel just before `boot`. **Fail at boot, not on first
use**: bind handlers and check signatures in `boot` when that is cheap.

The kernel registers every active bundle's resolved config under its type, so any service can
inject `MailConfig` directly. A bundle never registers its own config.

Each xtr library re-exports its config class from its `<pkg>.bundle` module alongside the
bundle, so an application configures it with a single import — `from xtr_messenger.bundle
import MessageBusConfig`, `from xtr_logging.bundle import LoggingConfig`, and likewise for
`xtr_clock.bundle` and `xtr_console.bundle`. All four do this.

### The zero-config contract

A package can arrive transitively, and *listed by another bundle* means *pulled in
automatically*. So with its default config a bundle must build and boot, do no I/O until a
service is requested, and never require the application to configure it. Every bundle's test
suite checks it:

```python
from xtr_dependency_injection.testing import assert_zero_config


async def test_mail_bundle_works_unconfigured() -> None:
    await assert_zero_config(MailBundle)
```

### Advertising a bundle

A library advertises its bundle under the `xtr_dependency_injection.bundles` entry point
group, named after the bundle:

```toml
[project.entry-points."xtr_dependency_injection.bundles"]
mail = "acme_mail.bundle:MailBundle"
```

Advertising activates nothing. It answers the one question the kernel's report cannot:
*which installed bundles did the application leave out?* `debug:bundles` lists them under
**Installed, not active**, so a package added and never listed shows up instead of silently
contributing no services. `installed_bundles()`, from `xtr_dependency_injection.bundle`,
returns them — importing each, so call it from a diagnostic, never from a build. A target that
cannot be imported, or is not an `@as_bundle` class, is skipped.

The kernel bundle is the one exception: this package never advertises it under the entry point
group. It is always active and always first, built in by the kernel itself, so there is nothing
to discover and nothing for `debug:bundles` to report as left out — advertising it would only
invite an application to list a bundle it can neither add nor remove.

## Configuration

Configuration is Python. A config type is a frozen dataclass or msgspec `Struct` buildable
with no arguments; its `__post_init__` validates it. The application provides or transforms
it with `@configure`, told apart by the signature:

```python
@configure  # base: replaces the bundle's default
def mail() -> MailConfig:
    return MailConfig(host="smtp.internal")


@configure  # transform: receives the current value
@when("prod")
def mail_prod(config: MailConfig) -> MailConfig:
    return replace(config, host=env("SMTP_HOST"))
```

Each bundle's config resolves in one deterministic order, and every step is recorded:

1. the default, `MailConfig()`;
2. the application's base provider — one under `@when`/`@when_not`, or in the environment's
   folder, wins over an unconditional one;
3. an `alias_of` forward (see below) — at most one per config;
4. other bundles' prepends, in bundle order (so they add to what the application chose);
5. the application's transforms — unconditional, then conditional (`@when`, `@when_not`, the
   environment's folder); by `priority`, then scan order.

### Environment folders

A subpackage directly under `<package>/config/packages/` or `<package>/config/routes/` is an
**environment folder**, named after an environment:

```text
app/config/packages/
├── __init__.py
├── mail.py          # every environment
└── dev/
    ├── __init__.py
    └── maker.py     # dev only
```

Its modules, its `__init__` included, are imported only when the kernel is built for that
environment, and after every common module, so what they configure or route comes after — a
base provider there wins over a common one, and a transform there runs after every common
transform. Another environment's folder is never imported. That is where a bundle listed for
`dev` only is configured: production does not install its package, and never imports the
module importing it. With `allowed_envs` set, a folder named after no allowed environment — a
typo — is an `UnknownEnvironmentFolderError` at build; without it, every folder counts as an
environment. `@when` and `@when_not` keep working in the common modules, for any environment.

### Prepending from another bundle

A bundle adjusts a peer's config in `prepend_extension`, by name when the peer may not be
active — the builder skips a target that is not active and records that in the report:

```python
def prepend_extension(self, builder: ContainerBuilder) -> None:
    builder.prepend_extension_config("logging", add_channel("mail"))
```

`builder.prepend_extension_config(target, transform)` accepts a name (string) or a config
type. A target that is not active — disabled for the environment, or an installed package's
advertised bundle the application left out — is skipped and reported; a name no bundle answers
to is a typo, and an error, as is a type no active bundle owns.

### `AliasOf` — forwarding a config key

A bundle whose config exposes a field `Annotated[C | None, AliasOf("target")]` forwards its
non-`None` value to bundle `target`. The owner's config resolves before its target's, whatever
the bundle order; an alias loop is a `CircularBundleDependencyError`. A forward conflicting
with an app base provider, or with another bundle's forward, raises
`ConflictingConfigProvidersError` naming both sources.

```python
from typing import Annotated
from xtr_dependency_injection import AliasOf


@dataclass(frozen=True)
class MailConfig:
    host: str = "localhost"
    logging: Annotated[LoggingConfig | None, AliasOf("logging")] = None
```

### Parameters

**Parameters** are values injected with `Annotated[str, Autowire(param="...")]`. The kernel
provides `kernel.name`, `kernel.package`, `kernel.environment`, `kernel.debug`, `kernel.project_dir`,
`kernel.share_dir`, `kernel.cache_dir`, `kernel.build_dir`, `kernel.log_dir`, `kernel.bundles`
(a mapping of
bundle name to `module:Class`) and `kernel.bundles_metadata` (a mapping of bundle name to
`{"path": ...}`, the directory the bundle's `get_path()` returns); bundles
add theirs with
`builder.set_parameter(name, value)`, the application with `@parameters`. They merge into
nested mappings and never override: a leaf set twice is a `ParameterConflictError` naming
both sources.

`kernel.share_dir` is where the processes of one application share files on a machine —
cache files, lock files: `var/share` in the project directory. It belongs to whoever owns the
project, so no other user of the machine can have created it first, as anyone can in the
system's temporary directory. Keep `var/` out of version control; nothing is created until
something writes there.

`kernel.cache_dir` is the environment's cache: `var/cache/<environment>` in the project
directory, one per environment, everything in it rebuildable. `kernel.build_dir` is where what
is only ever read goes; it is the cache directory itself. Every build outside the `test`
environment writes one file there — the engine's compiled factory code, see
[Factory code cache](#factory-code-cache) — and the cache warmers write the rest, see
[Cache warmers and clearers](#cache-warmers-and-clearers).

`kernel.log_dir` is where the project's processes write logs: `var/log` in the project
directory. Logs are shared across environments, so unlike the cache it is not scoped to one.
Nothing is created until something writes there.

`kernel.bundles_metadata` tells a bundle where every active bundle's files are — the templates or
translations it ships beside its code — wherever its package is installed. Each path is stored
escaped, so a `%` in it is never read as a parameter reference: `get_parameter` at runtime
returns it as written, while a bundle reading it during the build gets it escaped, as it would hand
it on to `set_argument`, and calls `builder.get_parameter_bag().unescape_value(...)` to work with
the path itself.

```python
from typing import Annotated
from xtr_dependency_injection import Autowire, as_service


@as_service
class Site:
    def __init__(self, name: Annotated[str, Autowire(param="kernel.name")]) -> None:
        self.name = name
```

A string anywhere in a bundle config or a parameter may **reference a parameter** between
percent signs. Configs are resolved before their bundle loads, parameters by
`ResolveParameterPlaceHoldersPass`:

| Written | Becomes |
|---|---|
| `"%kernel.project_dir%"` | the parameter's own value, whatever its type |
| `"%kernel.project_dir%/var/log"` | the value embedded — only a string or a number can be |
| `"100%%"` | `100%` |
| `"%env(int:PORT)%"` | the placeholder `env("int:PORT")` (see below) |

```python
@dataclass(frozen=True)
class MailConfig:
    spool: str = "%kernel.project_dir%/var/spool"
    password: str = "%env(MAIL_PASSWORD)%"
```

An unknown name is a `ParameterNotFoundError`, a loop a `ParameterCircularReferenceError`,
a mapping embedded in a string an `InvalidParameterTypeError`. While building,
`builder.get_parameter_bag()` returns the parameters as an `EnvPlaceholderParameterBag`
(`get`, `has`, `set`, `resolve_value`, `escape_value`, `unescape_value`, ...); at runtime a
service injects `ContainerBagInterface` to read the compiled ones.

### Environment variables: `env()`

`env()` never reads a value: it returns a **placeholder**, and the variable is read when a
service needing it is built. The container compiles without the environment it will run in,
a service nobody builds never reads its variables, and no report prints an `env()` value — a
placeholder renders as `env(SMTP_PASSWORD)`. A secret written straight into a config or a
definition argument, not through `env()`, is printed as it stands; keep such values behind
`env()`, or give the config a `__repr__` that hides them.

```python
@configure
def mail(config: MailConfig) -> MailConfig:
    return replace(
        config,
        host=env("SMTP_HOST"),
        port=env("SMTP_PORT", int, default=25),
        dsn=f"smtp://{env('SMTP_HOST')}:{env('SMTP_PORT', int)}",
        options=env("json:file:SMTP_OPTIONS_FILE"),
    )
```

Two spellings, one mechanism. `env("PORT", int)` is typed: `int`, `float`, `bool`, `str`
and an `Enum` class become the processor prefix they stand for, and any other callable is
applied to the value. `env("json:file:SECRETS")` is a processor chain, read right to left.
`"%env(...)%"` in a string is the same placeholder. `default=` is returned when the variable
is unset, and is the value a numeric placeholder carries while the kernel builds, so a
config's own validation still runs.

The value is resolved where it is injected: a config when a service asks for it (a resolved
copy, validated again), a parameter through `Autowire(param=...)`, a constructor, factory
or hook parameter annotated `Annotated[int, Autowire(env="int:PORT")]`, a definition argument
set with `set_argument`, and what a factory registered in `load_extension` closes over or
defaults to — a factory reading `config.host` gets the variable's value. A factory reaching a
placeholder through something else — another function, or an object such as the bundle
itself — fails the build with an `InvalidDefinitionError` pointing at `set_argument`. A
placeholder cannot
decide what the container contains: testing one in an `if` while the kernel builds raises
`EnvPlaceholderError`. A missing variable fails when the service needing it is built, as a
`ServiceResolutionError` caused by `MissingEnvironmentVariableError`.

| Prefix | Value |
|---|---|
| *(none)* / `string` | the raw string |
| `bool` / `not` | `1/true/yes/on` or a non-zero number is true; `not` negates |
| `int` | an integer: an optional sign then digits, nothing else |
| `float` | a number; anything else is an error |
| `trim` / `urlencode` / `base64` | stripped / percent-encoded / decoded |
| `json` / `csv` | an object, array or null / a list |
| `url` / `query_string` | a dict of the URL's parts / of the query |
| `file` | the content of the file the variable names |
| `key:K:` / `enum:C:` / `const:P` | item `K` / member of enum `C` / the `module.NAME` constant `P` names in the expression |
| `default:P:` | what follows, or parameter `P` when unset or empty |
| `defined` / `resolve` / `shuffle` | set and not empty / `%param%` and `%env(X)%` replaced / shuffled list |

A value is not configuration: the `%env(...)%` references `resolve` finds inside one may only
use `string`, `bool`, `not`, `int`, `float`, `trim`, `base64`, `urlencode` and `defined`, so a
variable's value cannot steer the processor into importing a module, reading a file or reaching
a parameter. `%param%` references in a value are unaffected.

Variables are read from the process environment — or from `Kernel(environ={...})`, which
gives one kernel its own — then from every **loader**: a service implementing
`EnvVarLoaderInterface` (`load_env_vars() -> Mapping[str, str]`) is autoconfigured and asked
for what the environment lacks, once until `kernel.reset`. A service implementing
`EnvVarProcessorInterface` (`get_env(prefix, name, get_env)`, `get_provided_types()`) adds
prefixes, or replaces built-in ones. Load `.env` files into the environment with
[xtr-dotenv](../xtr-dotenv) at the entry point, before the kernel is built.

## Scanning and autoconfiguration

The kernel imports the application package — and every active bundle's `resources` — sorted
by name, skipping `*.tests`, `*.test_*`, `*.conftest` and `*.__main__` (`DEFAULT_EXCLUDES`) and
what `exclude` adds, then the environment folders of the current environment. It considers
only the functions and classes a module *defines*. Each goes to exactly one place:

| Found | Becomes |
|---|---|
| `@exclude` | nothing |
| `@when` / `@when_not` not matching | nothing, reported as skipped |
| `@configure`, `@parameters`, `@compiler_pass`, `@on_boot`, `@on_shutdown`, `@as_decorator` | that queue |
| `@as_service`, `@as_alias`, `@as_tagged_item` | a definition, and a service candidate |
| anything else | a service candidate |

Service candidates are what bundles' **autoconfigurators** see. There are two flavours:

`ContainerBuilder.register_for_autoconfiguration(type)` returns a rule that tags every
definition whose built type has `type` in `__mro__` (nominal, by base type). The core bundle
uses it for `ResetInterface`:

```python
def build(self, builder: ContainerBuilder) -> None:
    _ = builder.register_for_autoconfiguration(ResetInterface).add_tag(
        "kernel.reset",
        method="reset",
    )
```

`ContainerBuilder.register_attribute_for_autoconfiguration(reader, callback)` lets a bundle
find services by a marker it defines itself. The console bundle registers commands this way:

```python
def build(self, builder: ContainerBuilder) -> None:
    builder.register_attribute_for_autoconfiguration(commands_declared_on, register_command)
```

Applications reach the same effect through decorators put on a class or interface:

```python
from xtr_dependency_injection import autoconfigure, autoconfigure_tag


@autoconfigure(tags=[("app.plugin", {"category": "core"})])
class Plugin: ...


@autoconfigure_tag("app.strategy")
class Strategy: ...  # every subclass tagged app.strategy
```

`@autoconfigure(tags=..., lifetime=..., factory=...)`: a callable tag-attribute value is
called once per concrete built class and returns the attribute mapping; `factory` turns a
matched class definition into a factory definition.

A bundle can scan a module only when a peer is active: `services.load("pkg.commands")` in
`load_extension` runs after every bundle has loaded (the late scan). A late scan may not declare `@configure`, `@parameters` or `@compiler_pass`: each is needed
before bundles load, so put it in an early resource.

Where a bundle the application lists is not active, the application's scan leaves out the
`resources` it names, so a package inside the application that a bundle active only in
development names — commands, demos, whatever they import — is never imported in another
environment. No `exclude` is needed for it. Where the bundle is active, the application's scan
walks that package as any other, and what it finds there is the application's.

### Development-only packages

A deployment installed without its development dependencies (`uv sync --no-dev`) has neither
the bundles the application lists for development nor the libraries only development uses —
while application modules may still import them: data to seed a database with, built on a
fixtures bundle and a fake-data library, say. Such a module is imported in every environment,
so in that deployment it would fail the scan. The same goes for a bundle installed everywhere
but listed for development only, whose development-only libraries are not.

The bundle list says which bundles each environment runs. Where a listed bundle does not run —
disabled for the environment, or not installed — what only it uses may be missing, so there,
and only there, the application's scan **sets aside** a module that fails to import because a
package it needs is not installed at all:

- **Inspected.** The module's code is run once more, in a namespace of its own, only to learn
  what it defines; each such package is stood in for where its import statements ask for it. A
  name taken from a stand-in can be subclassed, called, subscripted, compared, counted, used as
  a context manager, as a metaclass and as a decorator — bare (`@lib.register`) or as a factory
  handed a class (`@lib.depends_on(Users)`) — so module-level code built on it runs through and
  every class and function stays what the module defines. A module importing a set-aside module
  — `from . import sibling`, `import a.b as x`, a dotted name — every module of a set-aside
  package, and a package whose `__init__` re-exports a set-aside module, fails to import in
  turn, and is set aside the same way; so is an installed package whose own body needs a
  missing package. Modules importing one another are set aside together.
- **Only the inspected module is lied to, and only by its own import statements.** The
  namespace its code runs in is never among the loaded modules but while its own code runs,
  and nothing it is served ever is: a stand-in, or a module set aside before it. Every other
  module is imported truthfully, and stays as that import left it: an installed library, the
  application's models a fixture imports first, a module probing for the missing package
  (`try: import faker`, `find_spec("faker")`) — which learns it is missing, whichever order
  the scan finds it in. For the scan's length, importing a set-aside module is refused with an
  import error, as it fails at runtime — the same `ModuleNotFoundError`, naming the package
  not installed: a module that needs it fails, and is set aside in turn; one importing it
  optionally (`try: from app.fixtures import fake / except ImportError`) falls back, and is
  kept. Asking whether it exists (`find_spec`) is answered as ever. While its code runs, a
  set-aside module answers its own code and what that code calls (`inspect.getmembers`,
  `pkgutil.resolve_name`); another module — one a call of its body loaded, finding it among the
  loaded modules, or one holding it after the scan — is refused its names, and cannot import it,
  the same way. A failed import
  that a module catches (`try: import app.fixtures`) leaves nothing half-loaded of the
  application behind: the package it failed in is set aside at once, whichever order the scan
  finds them in — or, failing for a reason of its own, fails the build where the scan meets it.
- **Registered nowhere.** Nothing a set-aside module defines becomes a service, and no
  set-aside module is loaded once the scan ends: importing it later fails with the error it
  always had. Setting a package aside sets aside every module under it: one its `__init__`
  loaded before failing — a healthy module imported before a fixture — is taken out as it is,
  and never run again.
- **Refused when needed.** If anything would use one of its objects, the build fails with
  `SetAsideModuleUsedError`, naming the object, what would use it, the module and the missing
  package: an object carrying a marker of this package (`@as_service`, `@as_alias`,
  `@as_tagged_item`, `@configure`, `@parameters`, `@compiler_pass`, `@on_boot`, `@on_shutdown`,
  `@as_decorator`, `@autoconfigure`, `@autoconfigure_tag`), or one an active bundle's
  autoconfiguration would register — a command for
  the console bundle, a handler for the messenger, a fixture for a fixtures bundle listed in
  production. Each reader is asked about the object, and — for one under a stand-in decorator —
  about what the module holds in its place, so a marker put over that decorator is refused too.
  `@exclude` and a `@when` leaving the object out of the environment are honoured first.
- **Reported.** The scan report lists every set-aside module, what it needs, through which
  module, what it defines, and whether it is *expected*: it needs or reaches the package of a
  listed bundle that is not active (`compiled.report.render("scan")`, and `debug:bundles` when
  the console bundle is active). The build logs one INFO
  record on the `xtr_dependency_injection` standard-library logger, and a WARNING naming each
  module that is not expected — a helper using a development library alone, but also what a
  dependency missing from the installation or a mistyped import looks like.

What stays fatal, as before: every failed import where every listed bundle is active; a module
missing from the application or from a package that is installed; an import error naming a
module other than the missing package, even one raised while falling back from it
(`except ImportError: from app.models import Usr`) — one naming no module, or the missing
package itself (a library's "install the extra"), is read through to it; any failure other than
a missing package; a bundle's own resources needing a missing package.

## Definitions and compiler passes

`ContainerBuilder` — one method one purpose:

| Method | Does |
|---|---|
| `register(service, *, qualifier=, lifetime=)` | Register a new definition and return it |
| `set_definition(definition)` | Store a fully-built `Definition` |
| `get_definition(service, qualifier=)` | Fetch a definition by key |
| `has_definition(service, qualifier=)` | Test whether a definition exists |
| `find_definition(service, qualifier=)` | Resolve aliases and return the underlying definition |
| `remove_definition(service, qualifier=)` | Drop a definition |
| `get_definitions()` | All definitions |
| `set_alias(alias, target, *, alias_qualifier=, target_qualifier=)` | Point one key at another |
| `get_aliases / get_alias / has_alias / remove_alias` | Read all / read / test / drop an alias |
| `has(service, qualifier=)` | Definition or alias present |
| `find_tagged_service_ids(tag)` | Every definition carrying a tag |
| `get_parameter / has_parameter / set_parameter` | Read / test / write a parameter |
| `add_compiler_pass(compiler_pass, *, stage=, priority=)` | Register a `CompilerPassInterface` at a stage (only in `build`) |
| `get_compiler()` / `log(compiler_pass, message)` | The compiler (its `PassConfig` and log) / add to its log |
| `register_for_autoconfiguration(type)` | Nominal autoconfiguration rule by base type |
| `register_attribute_for_autoconfiguration(reader, callback)` | Marker-based autoconfiguration |
| `prepend_extension_config(bundle, transform)` | Transform another bundle's config |
| `get_extension_config(bundle)` | Read another bundle's current config |

Inside `load_extension`, a bundle registers services on the `ServiceConfigurator`:

- `services.set(cls_or_factory, *, qualifier=, lifetime="singleton")`
- `services.instance(obj, *, qualifier=)` — provide `obj` itself under `(type(obj), qualifier)`
- `services.alias(alias, target, *, alias_qualifier=, target_qualifier=)`
- `services.load("some.module", another_module)` — late scan

Every `Definition` is mutable and carries: `key`, `provider`, `kind` (`"class"` / `"factory"`
/ `"instance"`), `lifetime`, `origin`, `tags`, `decorates`, `priority`, `before`, `after`,
`arguments`. Methods on it: `add_tag(name, **attributes)`, `has_tag(name)`, `get_tag(name)`,
`clear_tag(name)`, `set_decorated_service(target, *, qualifier=, priority=, on_invalid=)`,
`set_argument(name, value)`, `set_arguments(mapping)`, `get_arguments()`.

An argument is given to the provider's parameter by name instead of injecting it; it must
name a parameter taken by keyword (or the provider takes `**kwargs`), an instance takes none,
and a decorator's argument cannot be its decorated service — `CheckDefinitionValidityPass`
fails the build otherwise. `ResolveParameterPlaceHoldersPass` resolves `%name%` references in
arguments, and `ValidateEnvPlaceholdersPass` checks their placeholders.

### Compiler passes and `PassStage`

A compiler pass implements `CompilerPassInterface` — one `process(builder)` method. The
application declares one with `@compiler_pass` on a class the kernel builds with no
arguments; a bundle adds instances with `builder.add_compiler_pass(...)` from `build`; a
bundle overriding `process` is itself a pass.

```python
from xtr_dependency_injection import ContainerBuilder, PassStage, compiler_pass


@compiler_pass(stage=PassStage.BEFORE_REMOVING, priority=10)
class DropOptionalDebugServices:
    def process(self, builder: ContainerBuilder) -> None: ...
```

The `PassConfig` runs the merge pass first — every bundle's `prepend_extension`, the configs
(their `%name%` references resolved), every `load_extension`, the late scan and the marked
definitions — then the five stages in
order: `BEFORE_OPTIMIZATION`, `OPTIMIZE`, `BEFORE_REMOVING`, `REMOVE`, `AFTER_REMOVING`.
Within a stage passes run by priority, highest first, and by registration order within a
priority: the built-in ones first, then bundle passes in bundle order, then the application's
in scan order.

| Stage | Priority | Pass | Does |
|---|---|---|---|
| `BEFORE_OPTIMIZATION` | 100 | `RegisterAutoconfigureAttributesPass` | `@autoconfigure` / `@autoconfigure_tag` markers become rules |
| | 100 | `AutowireAsDecoratorPass` | Scanned `@as_decorator` become decorating definitions |
| | 100 | `CheckSetAsideCandidatesPass` | Refuses a set-aside class or function an autoconfiguration reader would register |
| | 100 | `AttributeAutoconfigurationPass` | Runs `register_attribute_for_autoconfiguration` callbacks |
| | 100 | `ResolveInstanceofConditionalsPass` | Applies the autoconfiguration rules |
| | 100 | `RegisterEnvVarProcessorsPass` | Registers the environment variable processors and loaders |
| | 100 | `RemoveMissingDependenciesPass` | Drops `@remove_if_missing` services whose peer is absent |
| | -32 | `ResettableServicePass` (kernel bundle) | Checks every `kernel.reset` names an existing method |
| | -10000 | every bundle overriding `process` | Bundle order |
| | -10000 | `AddCacheWarmerPass`, `AddCacheClearerPass` (kernel bundle) | Hand every `kernel.cache_warmer` / `kernel.cache_clearer` service to the aggregate, by tag `priority` |
| `OPTIMIZE` | 0 | `ResolveParameterPlaceHoldersPass` | Resolves `%name%` references in the parameters and definition arguments |
| | 0 | `ValidateEnvPlaceholdersPass` | Refuses an unknown prefix, or a non-scalar placeholder embedded in a string |
| | 0 | `DecoratorServicePass` | Resolves decorations by priority, applies `on_invalid` |
| | 0 | `CheckDefinitionValidityPass` | Checks kind, provider, key, lifetime and arguments agree; refuses a placeholder a factory could only reach unresolved |
| | 0 | `ResolveReferencesToAliasesPass` | Points alias chains at their definition; refuses loops |
| `BEFORE_REMOVING` | 0 | `CheckAliasValidityPass` (kernel bundle) | Checks an alias target class implements the alias |
| `REMOVE` | 0 | `ReplaceAliasByActualDefinitionPass` | Gives every alias a forwarding definition; refuses a missing target |

Passes log through `builder.log(pass, message)`; `builder.get_compiler().get_log()` reads it.

### `@remove_if_missing`

Drops a service when a peer it needs is absent. A service tagged this way (tag name
`container.remove_if_missing`) is dropped by the built-in `RemoveMissingDependenciesPass`
(`BEFORE_OPTIMIZATION`, 100) when any of its conditions is unmet — so a decorator of it follows
its `on_invalid`, and every alias of it goes too:

```python
from xtr_dependency_injection import as_service, remove_if_missing


@remove_if_missing(service=MetricsCollector)
@as_service
class MetricsMiddleware: ...


@remove_if_missing(class_="acme_metrics.transports:Prometheus")
@as_service
class PrometheusExporter: ...
```

`service=` / `class_=` / `package=` are each an independent condition, and any non-empty
combination may be given in one call (an empty call is a `TypeError`); the decorator is
repeatable, and every tag on a definition must hold for the definition to survive.

**Notes:**

- `service=`, `class_=` and `package=` are each their own condition, evaluated independently;
  any non-empty combination may be given in one call and every condition must hold.
- `class_` carries a trailing underscore because `class` is a Python keyword.
- There is no `parent_packages` condition.

## Overrides and decoration

The application overrides a bundle's service by defining the same key — silently, and
recorded in the report. Two bundles defining one key is an error unless one calls
`builder.set_definition(...)` in `process`.

A decorator takes a service's place and receives the original through
`Annotated[T, AutowireDecorated()]`:

```python
from typing import Annotated
from xtr_dependency_injection import AutowireDecorated, OnInvalid, as_decorator


@as_decorator(Mailer)
class LoggingMailer(Mailer):
    def __init__(
        self,
        inner: Annotated[Mailer, AutowireDecorated()],
        logger: LoggerInterface,
    ) -> None: ...
```

Decorations of one service apply by `priority`, highest first: the highest wraps the
original. The decorator gets the decorated service's lifetime, lives only under the target's
key, and the original stays out of every `Sequence[Mailer]`. A bundle does the same by
calling `services.set(LoggingMailer).set_decorated_service(Mailer)`.

When the target is missing, `on_invalid=OnInvalid.EXCEPTION` (the default) fails the build;
`OnInvalid.IGNORE` drops the decorator; `OnInvalid.NULL` keeps it under the target key with
`None` for its `AutowireDecorated` parameter — the annotation must allow `None`.

## Container access

The kernel-provided container implements `ContainerInterface` from `xtr-service-contracts`
(get / has by type plus qualifier, and named parameters):

```python
from xtr_service_contracts import ContainerInterface


async def use(container: ContainerInterface) -> None:
    mailer = await container.get(Mailer)
    special = await container.get(Mailer, "special")  # qualified
    if container.has(MetricsCollector):
        ...
    name = container.get_parameter("kernel.name")
```

Services are keyed by `(type, qualifier)`: every id is a type, and an optional qualifier
selects between multiple registrations of the same type.

`container.get(T)` returns a singleton directly. When the service is registered
(`container.has(T)` is true) but the engine cannot build it, `get` raises a
`ServiceResolutionError` whose `.reason` is the engine's own message and whose message reads
`failed to resolve <T>: <engine message>`, with the engine error kept as `__cause__`. A
`lifetime="scoped"` or `lifetime="transient"` service exists only inside a scope, so asking
for one from the container is refused: those services are built inside a scope, so resolve
them from an injected callable, from `bind_callable(container, target, per_call_scope=True)`,
or from the container a [unit of work](#units-of-work) gives — the `ServiceResolutionError`
for a scope mismatch says exactly that.

A service that asks for a dependency the container has no definition for does not fail
obscurely at build: the compiler raises a `ContainerCompilationError` whose message reads
`<Owner>.<param> needs <Type>, which is not a registered service: mark it @as_service (or
alias it with @as_alias), or register it in a bundle's load_extension` — and `<Type>['q']`
when the dependency wanted a qualifier. The engine error stays reachable as `__cause__`, and
any origin notes the compiler attached (naming where each mentioned definition came from) are
preserved. The fix is the named `@as_service`, `services.set(...)` or alias — not a stack
trace from the engine.

Constructor injection uses our own markers, compiled to the engine:

```python
from typing import Annotated
from xtr_dependency_injection import Autowire, Injected, Target, as_service, on_boot


@as_service
class Reporter:
    def __init__(
        self,
        env: Annotated[str, Autowire(param="kernel.environment")],
        mailer: Annotated[Mailer, Target("smtp")],
    ) -> None: ...


@on_boot
async def warm(cache: Injected[Cache]) -> None:  # same as Annotated[Cache, Autowire()]
    ...
```

Each marker alone makes a parameter container-provided: `Injected[T]`, `Autowire(...)`,
`Target(name)`. `Annotated[T, Autowire(), Target("smtp")]` means the same as
`Annotated[T, Target("smtp")]`. `Target` beside `Autowire(param=...)` or `Autowire(env=...)`
is refused with a `ValueError` — a parameter is a parameter, an environment variable, or a
qualified service, never two of them.

A library that calls a user's callable — a command, a message handler — tells the parameters
it passes itself from the ones the container fills with `is_container_supplied(annotation)`,
true for every marker above, also inside a union such as `Injected[T] | None`. Asking it,
rather than looking for one marker, keeps every library in step with the container.

### `ServiceLocator`

A lazy `Mapping[Hashable, T]` (a `ServiceCollectionInterface`) that builds each entry only
when asked for it by name:

```python
from xtr_dependency_injection import ServiceLocator


def middleware_locator(container: ContainerInterface) -> ServiceLocator[Middleware]:
    return ServiceLocator(
        container,
        {"auth": (Middleware, "auth"), "log": (Middleware, "log")},
    )
```

`await locator.get("auth")` returns the service. `len(locator)`, `"auth" in locator`,
`locator.provided_services()` and `async for name, svc in locator` all work; an unknown name
raises `UnknownLocatorKeyError` (a `LookupError`).

#### Injecting a `ServiceLocator[T]`

`ServiceLocator[T]` is an injectable parameter type in its own right, the lazy sibling of
`Mapping[Hashable, T]`: declare it and receive a locator over the tagged services of `T` —
same collection rules (aliasing, `@as_tagged_item(index=...)`, qualifiers), same keys a
`Mapping[Hashable, T]` would hand you — without touching `ContainerInterface`. Nothing is
built until `await locator.get(name)`, so a service that uses two of ten registered handlers
builds two.

```python
@as_service
class Dispatcher:
    def __init__(self, handlers: ServiceLocator[Handler]) -> None:
        self._handlers = handlers  # keys: every qualifier a Mapping[Hashable, Handler] carries

    async def dispatch(self, name: str, message: Message) -> None:
        handler = await self._handlers.get(name)  # built here, the first time
        await handler(message)
```

A bare `ServiceLocator[T]` is container-supplied everywhere the container fills a parameter:
a constructor, a factory parameter, a `bind_callable` target, a `@on_boot` / `@on_shutdown`
hook, and a console command (which asks `is_container_supplied`). In a route, reach for it the
way you reach for any container service — through a marker, `Injected[ServiceLocator[T]]` — so
the framework knows to resolve it and it stays out of the OpenAPI schema (see
[FastAPI](#fastapi)):

```python
@app.get("/dispatch/{name}")
async def dispatch(name: str, handlers: Injected[ServiceLocator[Handler]]) -> Response: ...
```

`is_container_supplied(ServiceLocator[T])` is `True`, so a library calling a user's callable
treats it as container-supplied.

A locator resolves each entry in the scope its consumer was resolved in. A locator over
singleton-only members is a singleton and resolves from the root; one over any `scoped` or
`transient` member follows that lifetime and resolves from the scope its consumer lives in —
so a scoped consumer's locator reaches that consumer's scoped services, while a singleton
consumer cannot ask for a scoped-membered locator at all, refused at build with the same scope
error `container.get` gives. A locator you build yourself over the root container and a
`scoped` key raises that error, from `get`, when the key is asked for.

A type nothing registers yields an **empty** locator (`len(locator) == 0`), where an empty
`Mapping[Hashable, T]` is simply not injectable — the one place the two differ. A service that
is itself one of the `T`s can take a `ServiceLocator[T]` of them all, its own key included:
because resolution is lazy nothing is built at construction, so no build cycle forms, and
`await locator.get(own_key)` hands back the same instance.

### `bind_callable`

Returns an async function that calls a handler, a command or any callable with its
`Injected[...]` parameters filled. A class target is resolved from the container on first
call. What it needs is checked at bind time, so a bundle binding in `boot` fails at boot. A
call made inside a [unit of work](#units-of-work) joins it:

```python
from xtr_dependency_injection import bind_callable


bound = bind_callable(container, my_handler)
result = await bound(message)
```

### Units of work

A unit of work is one scope everything done for one message, job or task shares: a
`lifetime="scoped"` service — a database session — is built once per unit, seen by
everything in it, and released when the unit ends, even when it raised, which the service's
cleanup sees. Whoever owns the unit opens it; what runs inside joins it:

```python
from xtr_dependency_injection import bind_callable, current_unit_of_work, unit_of_work

async with unit_of_work(container) as unit:
    session = await unit.get(Session)  # the unit's own
    await bound_handler(message)  # a bind_callable call: the same Session
```

- `unit_of_work(container)` opens one — or joins the one that container already has open, so
  work started inside a unit shares its instances. `unit_of_work(container, join=False)` opens
  one of its own inside it, for new work — a message a worker received. A unit another
  container opened — a second kernel's — is never joined: this container opens its own, inside. The container it
  yields resolves scoped services as well as singletons.
- `current_unit_of_work()` returns the open unit's container, or `None` outside one.
- A unit is open only until it exits. A task started inside one and still running after it — or
  anything else holding a copy of the context it was open in — finds no unit there, and opens
  one of its own rather than being handed services the unit has already released.
- A call `bind_callable` bound without `per_call_scope` joins the unit its container has open
  where it is made: its `Injected[...]` scoped parameters, and a class target, come from the
  unit. Outside one, the call is a unit of work of its own. A `per_call_scope=True` call keeps a scope of
  its own, inside a unit or not, and that scope is the unit of what the call starts — a message
  a command dispatches shares the command's scoped services. So is a request's scope, for what
  the request starts. A message a worker receives is not something the command running that
  worker started: the worker handles it apart, and nothing it does joins the command's unit.
- A unit's container refuses to resolve once its unit has exited (`UnitOfWorkClosedError`);
  every container refuses once its kernel has shut down (`KernelShutDownError`).
- `open_unit_of(container)` returns the unit `container` has open in this context, or `None` —
  never a unit another kernel opened.
- Closing a unit is shielded from cancellation and bounded at 30 seconds
  (`ScopeTeardownTimeoutError` when nothing else is being raised). A cleanup that fails after a
  clean unit raises an `ExceptionGroup` of what failed. A cleanup that fails or runs
  out of time while the unit raised is a note on the unit's own error; either way it is also
  logged once, as a warning on the `xtr_dependency_injection` standard-library logger.
- State kept for one unit is a `UnitParticipantInterface` participant (from
  `xtr-service-contracts`, tagged `kernel.unit_participant`): `unit_began()` runs as each unit
  opens and `unit_ended(token)` as it closes. A context variable that must not reach a new
  connection is registered with `register_detached_variable(var, value)`
  (`xtr_dependency_injection.integration`); `detached_context()` is the context a server serves
  a new connection in. Registering one variable twice with different values raises
  `DetachedVariableConflictError`.
- In a debug kernel, a singleton factory reading `current_unit_of_work()` or
  `current_connection()` raises `UnitReadDuringSingletonBuildError`: the singleton would keep
  whichever unit happened to build it.
- A kernel lives in one event loop. An async singleton is built under a lock that belongs to the
  first loop waiting on it, so a container used from a second loop — a test kernel shared by
  tests that each run their own loop — can raise `RuntimeError`.
- A singleton factory must not wait on work in another task or unit that needs the same
  singleton: that work waits for the factory's lock, and the factory waits for it.

A library opens a unit around what it runs for one piece of work — the message bus does, per
message — and a service that needs "the one for this unit" resolves it from
`current_unit_of_work()`.

A service that opens units of work injects `ScopeFactoryInterface` rather than the whole
container — it gets exactly that one power, nothing else. The kernel registers it, so any
service can take it. What it registers is `ScopeFactory`, from
`xtr_dependency_injection.runtime`: it holds one container and forwards to
`unit_of_work(container, join=...)`, so a test can stand one up by hand with
`ScopeFactory(container)`. A service injects the interface, never the class:

```python
from xtr_dependency_injection import ScopeFactoryInterface, as_service


@as_service
class Worker:
    def __init__(self, scopes: ScopeFactoryInterface) -> None:
        self._scopes = scopes

    async def run(self, message: object) -> None:
        async with self._scopes.unit_of_work(join=False) as unit:  # a fresh unit per message
            session = await unit.get(Session)
            ...
```

`scopes.unit_of_work(join=...)` is `unit_of_work(container, join=...)` bound to the container the
factory was built for; `join` behaves exactly as it does there.

### Helpers for bundles

Small pieces every bundle with named, configured services ends up needing:

- **`Reference(service, qualifier=None)`** — a config value pointing at a service the container
  already provides, where the bundle would otherwise build its own: a client with its own pool
  and lifecycle, which the application keeps closing. `reference.exists_in(container)` checks
  it at boot, `await reference.resolve(container)` fetches it, and `str(reference)` names it
  briefly for an error message (`Redis['locks']`).
- **`bundle_active(builder, name)`** — whether the bundle `name` is active in this build, from
  any hook from `build` on: wire a peer's integration only when the peer is there
  (`if bundle_active(builder, "logging"): ...`). It reads `kernel.bundles`, so before `build` it
  answers `False`.
- **`bundle.get_path()`** — the directory of the package the bundle ships in, where the files it
  ships beside its code are found: by default the directory of the top-level package its class is
  defined in (the first directory of a namespace package), read from the imported package, never
  from disk. Override it for a bundle whose files live elsewhere; a bundle defined in an
  interactive session, in no directory, must. The kernel publishes every active bundle's as
  `kernel.bundles_metadata` (see [Parameters](#parameters)), which is what another bundle reads.
- **`alias_by_priority(builder, tag, interface)`** — in `process` or a compiler pass, aliases
  every service tagged `tag` under `(interface, "<tag>.<index>")` and returns those qualifiers,
  ordered by the tag's `priority` attribute (highest first; else the definition's priority, else
  0; ties keep definition order; a decorating service is left out). Hand the qualifiers to the
  service collecting them, which takes a `ServiceLocator` of `interface`, so it builds them in
  that order without being handed the container. A tag whose `priority` is not an integer is an
  `InvalidDefinitionError`.
- **`await optional_service(container, T, qualifier)`** — the service, or `None` when the
  container does not provide it: a logger for the bundle's channel, when logging is active.
- **`one_or_many(value)`** — a config field an application writes as one entry or several
  (`"redis://a"` or `["array", "redis://a"]`), as a tuple: a list or a tuple is several, anything
  else — a string included — one.
- **`named_factory(factory, name)`** — names a factory built once per configured name, so the
  container's report and its errors say `lock_store_reports` rather than `store` for each. It
  renames the function itself, so give it one made for that name, such as a closure.

```python
async def store(stores: tuple[StoreEntry, ...], container: ContainerInterface) -> ...: ...


services.set(named_factory(store, f"lock_store_{resource}"), qualifier=resource)
```

## Lifecycle

```
build()     environment → bundles → early scan → build() of every bundle →
            configs (default → app base → alias_of → prepends → app transforms) →
            load_extension → late scan → app-marked definitions (the merge pass) →
            compiler passes by stage → compile
boot()      bundle.boot() in order — the kernel's first, warming a cold cache →
            @on_boot (priority, then scan order)
shutdown()  @on_shutdown → wait for the open units (up to 30 s, a warning naming how many) →
            bundle.shutdown() in reverse → container.close(); every get after it raises
            KernelShutDownError
```

Hooks are injected: `Injected[...]` parameters are filled, sync or async. A boot that fails
shuts down the bundles that already booted, in reverse, and closes the container —
`@on_shutdown` hooks run only after a boot that succeeded; a `BaseException` (including
`KeyboardInterrupt`) triggers the same rollback and propagates. Shutdown runs every step even
if one fails, and raises the failures together as an `ExceptionGroup` — or, when a step raised
a `BaseException`, that one as it arrived, once every step ran. A generator factory's
cleanup runs as the container closes; put cleanup that must survive an error in `finally`,
because wireup throws a scope's error into the generator.

### `kernel.reset`

Reset between messages — built singletons only: a scoped or transient service ends with its
unit, so it is never reset and never tracked. The core bundle calls
`builder.register_for_autoconfiguration(ResetInterface).add_tag("kernel.reset", method="reset")`,
so any service explicitly inheriting `ResetInterface` (from `xtr-service-contracts`) is reset
by `ServicesResetter` between messages. A service opts in explicitly with
`services.set(X).add_tag("kernel.reset", method="clear")` — the `method` is required, and
`ResettableServicePass` fails the build when the service has no such method; only *built*
services are tracked and reset. A tagged method may be sync or async: `ResetInterface.reset` is
awaited, and a method named by an explicit tag is awaited when it returns an awaitable, so a
service whose state is its own can clear it synchronously.

```python
from xtr_service_contracts import ResetInterface
from xtr_dependency_injection import ServicesResetter, as_service


@as_service
class Cache(ResetInterface):
    async def reset(self) -> None: ...


async def between_messages(container: ContainerInterface) -> None:
    resetter = await container.get(ServicesResetter)
    await resetter.reset()
```

Ordering — `@as_tagged_item(index=, priority=, before=, after=)`: collection order = global
priority desc, ties broken by `before` / `after` constraints. A contradiction, unsatisfiable
bound or cycle raises `ServiceOrderError`. An alias takes its target's place: tagged items
collected through `@as_alias(Base, qualifier=...)` come out of `Sequence[Base]` and
`Mapping[Hashable, Base]` in the order their classes were given, whatever order the aliases
were declared in.

### Cache warmers and clearers

A **cache warmer** fills part of the cache ahead of its first use; a **cache clearer** empties a
cache that removing `kernel.cache_dir` does not reach — one on a server, or in a directory of its
own. The core bundle tags every service explicitly inheriting `CacheWarmerInterface` with
`kernel.cache_warmer`, and every one inheriting `CacheClearerInterface` with
`kernel.cache_clearer`, and registers a `CacheWarmerAggregate` and a `ChainCacheClearer` that run
them in order — the tag's `priority` attribute, highest first, then registration order. A bundle
tags a service explicitly with `services.set(X).add_tag("kernel.cache_warmer", priority=10)`.

**The kernel warms a cold cache when it boots**, before any other bundle boots: the warmers that
are not optional run once, and `WarmedCache` writes a stamp — `.warmed` in `kernel.cache_dir` —
naming the build they ran for. Every later start reads that stamp and runs nothing. The cache is
cold when there is no stamp (the first start, or the first after `cache:clear --no-warmup`), or
when the stamp names another build: another environment or debug flag, or a warmer added,
removed, or whose module was written since — an upgrade, or an edit. Anything else a warmer reads
is not tracked: run `cache:clear` when it changes. One process at a time warms, under a file lock
in the cache directory (`async with WarmedCache.lock()`, waiting without blocking the event loop,
and cancellable); another starting meanwhile waits, then finds the cache warm. `cache:clear`
holds the same lock across clearing, removing and warming. An
application without warmers touches nothing.

The console bundle's `cache:warmup` and `cache:clear` commands run the warmers on demand — as a
deploy step, so the first start does not pay for it — and write the stamp when they are done.

A warmer that is **optional** — its cache can also be filled bit by bit, on first use — runs only
once `enable_optional_warmers()` is called, which `cache:warmup` does unless told not to. A warmer
writing files subclasses `CacheWarmer`, whose `_write_cache_file` replaces a file in one step, so
a process reading the cache meanwhile never sees half of one:

```python
from pathlib import Path

from xtr_dependency_injection import CacheWarmer, as_service


@as_service
class RoutesWarmer(CacheWarmer):
    async def warm_up(self, cache_dir: Path, build_dir: Path | None = None) -> None:
        self._write_cache_file(cache_dir / "routes.json", "{}")

    def is_optional(self) -> bool:
        return True
```

The kernel and the commands create `kernel.cache_dir` before warming; a warmer creates any
directory below it that it writes into.

## Factory code cache

Creating the container, the engine writes Python source for every factory and compiles it —
most of what that step costs. A build keeps the compiled code in
`kernel.build_dir/container/factories.<interpreter>.bin`, and the next build loads it instead of
compiling again: in an application of some 450 services, the step goes from about 210 ms to 80.

There is nothing to refresh by hand, in development or anywhere else. Every build still runs
every bundle, scan and pass, and the engine still writes every factory's source from the
definitions as they are now; only turning text compiled before into code is skipped. A service
added or changed — a new dependency, another argument — writes other source, which is compiled
and kept like the rest; a changed method body is not part of that source at all. The file keeps
only what the last build used.

- The `test` environment keeps no cache: its builds compile every factory and write nothing.
- A directory that cannot be written — a read-only installation — leaves the build uncached,
  never failed. Write it at image build by running any command once, `cache:warmup` say.
- The file carries a digest of its content, checked before any of it is read as code: a file
  damaged on disk, cut short, or written by an earlier release is a cold cache, never failed.
- `cache:clear` removes it with the rest of the environment's cache.
- `debug:boot` says how many factories the last build loaded and how many it compiled.
- The testing plugin keeps the factory code of the kernels a suite builds for other
  environments in the session's temporary directory, out of the project — see
  [Testing](#testing).

## FastAPI

Install the `fastapi` extra to serve an application over HTTP, and
[xtr-http-kernel](../xtr-http-kernel) for the entry point that wires it:

```sh
uv add "xtr-dependency-injection[fastapi]" xtr-http-kernel
```

With the framework installed, the same markers this package already uses in a constructor
also work in a route. `Injected[T]`, `Annotated[T, Autowire(param=...)]`,
`Annotated[T, Autowire(env=...)]` and `Annotated[T, Target("name")]` each stand for a
FastAPI dependency, so the framework resolves them through the container while it fills the
rest of the signature the way it always does:

```python
from typing import Annotated

from fastapi import FastAPI
from xtr_dependency_injection import Autowire, Injected, Target
from xtr_http_kernel import setup

from app.kernel import kernel

app = FastAPI()
setup(app, kernel)


@app.get("/invoices/{invoice_id}")
async def read_invoice(
    invoice_id: int,  # a path parameter, filled by FastAPI
    repo: Injected[InvoiceRepository],  # resolved from the container
    env: Annotated[str, Autowire(param="kernel.environment")],
    mailer: Annotated[Mailer, Target("smtp")],
) -> Invoice:
    return await repo.get(invoice_id)
```

The markers carry only what the container needs, so the OpenAPI schema and the endpoint's
documented parameters stay the HTTP ones — `invoice_id` here — and the injected services never
appear. Plain `Depends` is untouched and stays the default for everything else: a request-body
model, a security scheme, a dependency written as a function. Reach for a marker only to pull a
container service into a route; reach for `Depends` for everything FastAPI already does.

`xtr_http_kernel.setup(app, kernel)` is the one call an application makes — it attaches the
kernel and runs the boot hooks inside the app's lifespan. The seam it builds on lives here, in
`xtr_dependency_injection.integration.fastapi`, and an application never calls it directly:

- `attach(app, compiled)` stores a compiled kernel's container on the application so the route
  resolvers can read it; `detach(app)` removes it, and attaching a second kernel without
  detaching the first is a `FastapiIntegrationError`.
- `request_scope(app, connection_scope)` opens the container scope a request's scoped services
  live in, for the span of that request, on the request's own connection — the scope the server
  built for it.
- `provider(...)` derives the resolver a marker turns into.
- `current_connection()` returns the framework's own request object for the request being
  served — the one the body, the form and the parsed JSON are cached on — so a per-request
  factory in an integration package can build from it and share the reads the framework has
  already made instead of consuming the wire a second time.
- `connection_of(connection_scope)` returns that same object to whoever holds the connection's
  scope, or `None` until a marker of that request has resolved.

These exist for an entry point such as xtr-http-kernel to build on; an application uses
`setup` and the markers, nothing lower.

A request is resolved against what was opened on its own connection, never against what the
running context carries. A server gives no promise about the context a request's task starts
with — on a kept-alive connection it can be a copy of an earlier request's — so a marker finds
its scope on the connection the framework hands it, the connection a resolver publishes lands
in that scope and nowhere else, and nothing a request published is readable once its scope has
exited. A request started from another one's context starts with nothing of that request.

`current_connection()` is plumbing of that same kind, and application code does not call it. A
service the container builds for a request is built by the container, not by the framework, so
it cannot declare a request parameter of its own; every resolver publishes the connection the
framework handed it before it resolves, and the function reads that one. The caller it exists
for is a per-request factory in an integration package — [xtr-http-kernel](../xtr-http-kernel)'s
request factory — which turns that object into the request it registers, so the request a
service receives carries the body the framework has already read.

What to reach for instead:

- In a route, take the framework's own `request: Request`.
- In a route or a service that wants the request as a message, take
  `Injected[ServerRequestInterface]` — or a plain `ServerRequestInterface` constructor
  parameter. That interface comes from
  [xtr-http-message-contracts](../xtr-http-message-contracts) and is registered by
  xtr-http-kernel. It belongs to one request, so the container refuses a singleton that depends
  on it while it compiles: `ContainerCompilationError ... Singletons can only depend on other
  singletons.`

For anyone who calls `current_connection()` anyway, the rules it is bound by:

- Only something built for one request may read it: a `lifetime="scoped"` service, a transient
  one, or a factory of either. A singleton — the lifetime `@as_service` and `services.set` take
  when none is given — is built once for the application's life, so it would keep the connection
  of whichever request happened to build it and hand that stale path, those stale headers, to
  every request after.
- It stays readable for as long as the request's scope is open, and that outlasts the response:
  a background task the framework runs once the response has gone out still reads the connection
  of the request that queued it.
- On a WebSocket route the connection is the `WebSocket` — a resolver is handed the connection
  class a request and a socket share, whichever of the two is being served.
- Outside a served request — in a command, in a worker, or on a route that declared no marker —
  there is none, and it raises `FastapiIntegrationError`.

A scoped service built for a request is released after the response is sent — FastAPI's own
timing for a dependency's cleanup — so a service that opens a unit of work per request commits
or rolls back once the response has gone out.

A marker that resolves before a kernel is attached, or outside an open request scope, raises
`FastapiIntegrationError` naming what is missing, rather than failing deep in the engine.

## Testing

```python
from xtr_dependency_injection.testing import boot_for_test

async with await boot_for_test(kernel, overrides={Mailer: FakeMailer()}) as booted:
    ...
```

`boot_for_test` builds for the `test` environment and applies overrides before any boot hook
runs. Keys may be `Type` or `(Type, qualifier)` tuples. The opt-in pytest plugin provides
`booted_kernel` and `container` fixtures; override `xtr_kernel` to return your kernel:

```python
pytest_plugins = ["xtr_dependency_injection.testing.pytest_plugin"]


@pytest.fixture
def xtr_kernel() -> Kernel:
    return kernel
```

The plugin requires anyio's pytest plugin and `@pytest.mark.anyio` on async tests;
pytest-asyncio strict mode is unsupported.

The plugin also keeps the factory code of every kernel the session builds in the session's
temporary directory (the `xtr_factory_code_root` fixture, used by every test): a suite building
kernels for `dev` or `prod` leaves nothing in the project. A library whose tests build kernels
enables it for that alone.

To swap services in a served application, override before it boots. `apply_overrides(compiled,
overrides)` installs replacements on a compiled kernel — the same keys `boot_for_test` takes, a
`Type` or a `(Type, qualifier)` pair — so every boot hook, and every route that resolves later,
sees the fakes. Attach the kernel to the app after overriding:

```python
import httpx
from xtr_dependency_injection.testing import apply_overrides
from xtr_dependency_injection.integration.fastapi import attach

compiled = kernel.with_env("test").build()
apply_overrides(compiled, {Mailer: FakeMailer()})
attach(app, compiled)

transport = httpx.ASGITransport(app)
async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
    response = await client.get("/invoices/1")
```

## Diagnostics

`compiled.report` — also `KernelInterface.report` inside the container — records what the
build decided. `report.render()` prints it as plain-text tables:

```
Bundles
=======
Name    Source    State   Required  Class                                                       Reason
------  --------  ------  --------  ----------------------------------------------------------  ------
kernel  kernel    active  -         xtr_dependency_injection.kernel.kernel_bundle:KernelBundle
mail    listed    active  -         acme_mail.bundle:MailBundle

Configs
=======
Bundle  Steps                                                                Value
------  -------------------------------------------------------------------  ------------------------------------
kernel  default                                                              NoConfig()
mail    default -> base shop.config:mail -> transform shop.config:mail_prod  MailConfig(host='smtp.internal:465')
```

Render one section with `render("bundles" | "configs" | "definitions" | "scan" | "boot")`. The
console bundle exposes them as `debug:bundles`, `debug:config`, `debug:container` and
`debug:boot`.

The scan section lists the modules imported, the objects an environment condition left out,
and the modules set aside where a listed bundle is not active (see
[Development-only packages](#development-only-packages)); `report.scan.set_aside` holds them as
`SetAsideReport` entries.

The boot section says what the build cost: every phase — `bundle list`, `bundle resolution`,
`scan`, `bundle build`, `compile`, `emission`, `container` — with its duration, the modules
loaded once it ended and the packages that loaded the most during it, then how many modules
were loaded before the build began and the process's peak memory. Most of a build is spent
importing modules, so this is where a slow start shows which bundle or package to look at.
`report.boot` holds it as a `BootReport` of `BootPhase` entries; every build records it.

```
Boot
====
Phase              Seconds  Modules  Loaded
-----------------  -------  -------  ---------------------------------------------------------------------------------------------------------
bundle list        0.716    3045     xtr_security_http +209, sqlalchemy +172, xtr_messenger +133, xtr_security_core +102, xtr_http_kernel +101
bundle resolution  0.044    3131     xtr_http_client +44, httpx +23, click +12, idna +5, difflib +1
scan               0.116    3341     shop +175, pydantic +23, xtr_scheduler +5, xtr_http_kernel +3
bundle build       0.001    3341     -
compile            0.093    3466     xtr_orm +24, xtr_security_jwt +22, xtr_http_kernel +10, xtr_messenger +10, xtr_translation +10
emission           0.082    3466     -
container          0.078    3466     -
total              1.130    3466

Modules loaded before the build: 679
Peak memory: 176.6 MiB
Factory code: 2261 loaded from the cache, 0 compiled
```

## Plain wireup — `integration.wireup`

The module `xtr_dependency_injection.integration.wireup` is the **only** engine-facing public
module. It exports three helpers:

- `injectables(bundles, *, configs=, env=, scan=)` runs the same pipeline the kernel does —
  bundle requirements, configs, load, autoconfigure, process — without scanning an application
  package, and returns the wireup injectables to spread into
  `wireup.create_async_container(injectables=[...])`. wireup's `config=` stays the caller's,
  so a bundle or `@parameters` producing parameters is refused;
- `create_container(bundles, *, configs=, env=, scan=, parameters=, environ=)` compiles the
  same injectables together with every parameter — the kernel's, the bundles', `@parameters`',
  the caller's `parameters`, and what `Autowire(env=...)` reads — into a
  `wireup.AsyncContainer`;
- `engine_container(kernel)`, which unwraps a compiled or booted kernel down to its
  `wireup.AsyncContainer` for a caller that drives the engine directly.

To serve an application over HTTP, use [FastAPI](#fastapi) and
`xtr_http_kernel.setup(app, kernel)` — not the engine container. This module is for a caller
building its own container by hand, not for wiring a route.

Bundle *classes* are listed (not instances); every listed class is active (`{"all": True}`
semantics), and required peers are pulled in recursively. Boot hooks do not run.

Everywhere else, the public API stays behind `ContainerInterface`.

## Concepts

| Concept | Our API | What it does |
|---|---|---|
| Bundle | `Bundle[ConfigT]` + `@as_bundle(...)`: `build` / `prepend_extension` / `load_extension` / `process` | One integration seam per library |
| Required peer | `@required_bundle(target, ignore_on_invalid=...)` | Pull another bundle in recursively |
| Root bundle list | `<package>/config/bundles.py` `BUNDLES = {Bundle: {"env": True}}` | The application picks its bundles, per environment |
| Bundle config | A typed config class buildable with no arguments; `__post_init__` validates | Configuration is Python, not files |
| Application config | `@configure` functions | Provide or transform a bundle's config |
| Environment gate | `@when("prod")` / `@when_not("prod")` | Skip a scanned object outside its environment |
| Parameters | `@parameters`, `%name%` references, `ContainerBagInterface` | Named values injected by key |
| Environment variables | `env("X", int, default=...)`, `"%env(X)%"`, `Autowire(env=...)`, `EnvVarProcessorInterface`, `EnvVarLoaderInterface` | Read when the service needing them is built |
| Config forwarding | `Annotated[C \| None, AliasOf("target")]` | Send a config field to another bundle |
| Scanning | The kernel scan + `services.load(...)` | Discover services under a package |
| Nominal autoconfiguration | `builder.register_for_autoconfiguration(T)` | Tag every subclass of `T` |
| Marker autoconfiguration | `builder.register_attribute_for_autoconfiguration(reader, callback)` | Tag services by a marker a bundle defines |
| Class-level autoconfigure | `@autoconfigure(...)` / `@autoconfigure_tag(...)` | The application's equivalent, on a class |
| Registering services | `services.set` / `services.instance` / `services.alias` / `services.load` | The bundle's service-registration surface |
| Aliasing | `@as_alias(alias, *, qualifier=)` | One type reachable under another |
| Tagged ordering | `@as_tagged_item(index=, priority=, before=, after=)` | Deterministic collection order |
| Compiler pass stages | `PassStage.BEFORE_OPTIMIZATION / OPTIMIZE / BEFORE_REMOVING / REMOVE / AFTER_REMOVING` | Five stages, priority-ordered within each |
| Compiler passes | `CompilerPassInterface`, `Bundle.process(builder)` + `@compiler_pass(stage=, priority=)` on a class | See and adjust every definition |
| Conditional removal | `@remove_if_missing(service= / class_= / package=)` | Drop a service when a peer is absent |
| Decoration | `@as_decorator(T, priority=, on_invalid=OnInvalid.*)` + `Annotated[T, AutowireDecorated()]` | Wrap a service and receive the original |
| Parameter and target injection | `Autowire(param=...)` / `Target(name)` | Inject a parameter, or select a qualified service |
| Tag collections | `Sequence[T]` / `Mapping[Hashable, T]` / `ServiceLocator[T]` | Inject every tagged service — eagerly, or lazily by name |
| Reset between messages | `builder.register_for_autoconfiguration(ResetInterface).add_tag("kernel.reset", method="reset")` | Reset built singletons between messages; scoped services end with their unit |
| Cache warm-up and clearing | `CacheWarmerInterface` / `CacheClearerInterface`, run by `CacheWarmerAggregate` / `ChainCacheClearer` | Fill the cache ahead of use; empty caches outside `kernel.cache_dir` |
| Lifecycle | `async Bundle.boot()` / `async Bundle.shutdown()` reading `self.container`; `@on_boot` / `@on_shutdown` | Async startup and cleanup |
| Unit of work | `unit_of_work(container)` / `current_unit_of_work()` | One scope shared by everything done for one piece of work |
| Container access | `xtr_service_contracts.ContainerInterface` — kernel-provided | Get / has by type plus qualifier, plus named parameters |
| Lazy service map | `xtr_dependency_injection.ServiceLocator[T]` | An injectable `Mapping[Hashable, T]` that builds each entry on demand, in the consumer's scope |
| Diagnostics | `CompiledKernel.report`, `debug:*` commands | Inspect bundles, configs, definitions, scan |

### How our API behaves

- **Services are keyed by type plus an optional qualifier.** Every id is a class; two
  registrations of the same class are told apart by a string qualifier, and `Target(name)`
  picks one at an injection site.
- **`class_` in `@remove_if_missing` carries a trailing underscore** because `class` is a
  Python keyword.
- **`service=` / `class_=` / `package=`** in `@remove_if_missing` are each an independent
  condition, and any non-empty combination may be given in one call; every condition must
  hold for the service to survive.
- **`Autowire` selects by type**, not by a service id: an autowired dependency is chosen by
  its type plus an optional `Target` qualifier.
- **`@as_alias` is unconditional and every service is reachable**: gate a definition with
  `@when` / `@when_not` on the class instead of asking the alias to condition itself.
- **`env(name, bool)`** reads `1/true/yes/on` or a non-zero number as true, anything else as
  false, so `env("DEBUG", bool)` on `"0"` is `False`, not truthy.
- **Environment variables are read when needed**, not while building: a missing one fails the
  service that needs it, on first use.
- **`container.get()` returns singletons directly**; a `lifetime="scoped"` / `"transient"`
  service must be resolved inside a scope. An unknown dependency is reported as a guided
  build error naming the service and the missing type, not an engine stack trace.
- **`@as_service` is explicit**: registration is opt-in per class, and there is no
  unused-service pruning.
- **`boot` and `shutdown` are async.**
- **No lazy proxies, no synthetic services, no abstract or parent definitions, no
  public/private pruning.**
- **Installing a package does not activate a bundle**: an advertised bundle is only reported,
  so the application lists root bundles.

## Errors

Every error derives from `DependencyInjectionError` and carries its data as typed attributes.
`ServiceNotFoundError`, `ParameterNotFoundError` and `UnknownLocatorKeyError` are also
`LookupError`s, so a caller can catch either the specific type or the built-in.

| Error | Raised when |
|---|---|
| `BundleDefinitionError` | A bad `@as_bundle` / `@required_bundle`, a reserved name, a bundle or config not buildable with no arguments, two bundles sharing a config type, a bad `"module:Class"` target |
| `CacheFileWriteError` | `CacheWarmer._write_cache_file` could not write its file; the filesystem's error is its `__cause__` |
| `DuplicateBundleError` | Two bundles share a name |
| `MissingBundleError` | A required bundle is absent, skipped, excluded or disabled, or a listed bundle is active where its package is not installed |
| `CircularBundleDependencyError` | Bundle dependencies loop |
| `InvalidEnvironmentError` | The environment is not in `allowed_envs` |
| `UnknownEnvironmentFolderError` | A folder under `config/packages/` or `config/routes/` is named after no environment in `allowed_envs` |
| `ResourceImportError` | A scanned module failed to import — where a listed bundle is not active, other than for a package that is not installed, or still when imported again with it stood in for |
| `SetAsideModuleUsedError` | An object of a set-aside module would be used: it carries a marker of this package, or an active bundle's autoconfiguration would register it |
| `ConfigProviderError` | A bad `@configure` / `@parameters`, one found too late, `NoConfig` targeted, a bad parameter key, two queue markers on one object, an `alias_of` value of the wrong type |
| `UnknownConfigTypeError` | No active bundle owns a configured type |
| `ConflictingConfigProvidersError` | Two base providers, or an app base and an `alias_of`, in one group |
| `ParameterConflictError` | A parameter set twice |
| `MissingEnvironmentVariableError` / `InvalidEnvironmentVariableError` | A variable a service needs is unset / a processor or cast refuses its value |
| `EnvPlaceholderError` | A placeholder used as a value while building, an unknown prefix, a non-scalar embedded in a string, a lazy parameter read raw |
| `ParameterCircularReferenceError` / `InvalidParameterTypeError` | `%name%` references loop / a non-scalar embedded in a string |
| `DuplicateServiceError` | Two bundles, or two application definitions, claim one key |
| `UnknownServiceError` | `set_definition` / `remove_definition` / `decorate` / `alias` target nothing |
| `InvalidDefinitionError` | A definition's provider does not match its kind or key, an unknown lifetime, a `kernel.reset` without a usable `method`, a bad `remove_if_missing` tag, an alias target class not implementing the alias, an argument that does not fit its provider, a factory reaching a placeholder it would receive unresolved |
| `ServiceCircularReferenceError` | An alias chain loops back on itself |
| `DecoratorSignatureError` | A decorator without exactly one `Annotated[T, AutowireDecorated()]` parameter of the decorated type |
| `ServiceOrderError` | `@as_tagged_item` `before` / `after` contradict a priority or cycle |
| `ContainerCompilationError` | The engine failed to compile the container |
| `ServiceResolutionError` | The engine failed to build a registered service |
| `ServiceNotFoundError` / `ParameterNotFoundError` | `container.get` / `get_parameter` miss (`LookupError`) |
| `InvalidArgumentTypeError` / `InvalidArgumentError` | An API given something of the wrong kind (`TypeError`) / a value it cannot use (`ValueError`) — `services.set` given neither a class nor a function, `Target` beside `Autowire(param=...)`, `Kernel(None)` |
| `BuilderPhaseError` / `BuilderFrozenError` | A builder operation in the wrong phase / after compilation |
| `KernelAlreadyBootedError` | A compiled kernel booted twice |
| `UnknownLocatorKeyError` | `ServiceLocator.get` with an unknown name (`LookupError`) |
| `UnitOfWorkClosedError` | A unit's container asked for a service after its unit exited |
| `KernelShutDownError` | A container asked for a service after its kernel shut down |
| `ScopeTeardownTimeoutError` | A unit's scoped services did not finish closing within 30 seconds, and nothing else was being raised |
| `UnitReadDuringSingletonBuildError` | A singleton factory read the open unit or connection, in a debug kernel |
| `DetachedVariableConflictError` | One context variable registered as detached twice, with different values |
| `FastapiIntegrationError` | A route resolves with no kernel attached or no open request scope, the current connection is read outside a served request, or a second kernel is attached to an application one already serves |

## Known limitations

- **Global registries remain.** The libraries' decorators still fill their process-wide
  default registries, so a command name is registered at import: `@when("dev")` and
  `@when("prod")` commands of one name clash. Use distinct names.
- **Some library state is process-wide** across kernels: `Clock.set`, and messenger's
  message-name registry.
- **asyncio only** for `kernel.run`.
- **Annotations must be importable at runtime** wherever wireup or the kernel reads them —
  not under `TYPE_CHECKING`.
- **No bundle activation by discovery** and no command that edits `config/bundles.py`: advertised
  bundles are reported by `debug:bundles`, never activated.
- **Environment placeholders are process-wide.** A placeholder stands for its expression, not
  for a kernel: every kernel reads it through its own processors, and the process keeps one
  placeholder per distinct `env()` expression.
- **Numbers and strings stand in for their placeholder while building**: validation sees the
  `default`, else `0` or the token.
- **A set-aside module runs under stand-ins.** Its module-level code runs to learn what it
  defines, and what it hands to other modules meanwhile stays with them: a class registering
  itself with another module — an installed library's, or one of the application's
  (`__init_subclass__`, a metaclass, a decorator's registry) — an `atexit` hook, a table added
  to shared table definitions, a value put in a registry. Code handing a stand-in to a library
  that inspects it at import time — a
  `json.dumps` of fake data, unpacking `a, b = fake.pair()` — fails the build, naming the
  module and what it needs. A stand-in base cannot sit beside `Protocol`, nor parametrise
  `Generic`.
- **Only a set-aside module's own import statements are served.** A function of another module
  it calls at module level (`fake = helpers.faker()`), or its own `importlib.import_module`,
  imports truthfully: reaching a missing package or a set-aside module that way fails the
  build, naming the function. Import the library in the fixture module itself. A fixtures
  package whose `__init__` imports its own modules that way (`for info in
  pkgutil.iter_modules(__path__): importlib.import_module(...)`) fails the build likewise:
  import them with import statements, or let the fixtures library find them. A value the
  module hands to another module's function (`registry.add(fake)`), or to a cache of the
  standard library (`Optional[faker.Thing]` is kept by `typing`), stays there.
- **What fails part-way runs part-way again.** A module failing to import runs the lines
  before its failing import once for each truthful import of it — the scan's, any a module
  makes and catches, and the one settling a package such a caught import left half-loaded — and
  once more when its code is run to see what it defines. Keep imports at the top of fixture
  modules.
- **The rest of a set-aside module runs too, once.** Run to see what it defines, its code goes
  on past the import that failed, and the modules it imports there are imported truthfully:
  what they register stays registered, and one that fails fails the build — the error says
  where it was raised.
- **Set aside once per scan.** A healthy module a fixtures package loaded before failing is set
  aside as it is, and out of the loaded modules after the scan: a second scan in the same
  process runs it again. Keep what such a module registers at import idempotent.
- **The refusal is found by `find_spec` with a loader of its own.** Asking whether a set-aside
  module exists finds it where it lies, but the record's loader is the one refusing it.
- **A set-aside module refuses its names as an import error.** Another module reading one —
  `getattr(module, "x", None)`, `hasattr` — gets the `ModuleNotFoundError` an import of it
  would, not an `AttributeError`. Its `__dict__`, which the standard library reads (dataclasses,
  typing), is answered to anyone: a module taking the set-aside module out of `sys.modules`
  while its code runs, and reading `vars()` of it, is not refused.
- **The refusal is always a `ModuleNotFoundError`.** It names the package not installed that a
  truthful import fails for, even where that import fails with another import error — a
  library's own `ImportError("install it with [fake]")`: a module catching only
  `ModuleNotFoundError` there falls back in one order and fails in the other. Catch
  `ImportError`.
- **A half-loaded package is settled once the importing module is done.** A module catching a
  failed import of a package (`try: import app.fixtures`) and, in the same body, reaching one of
  the modules that package had loaded (`import app.fixtures.load`) finds it loaded or not
  depending on the order the scan meets them in — and, reaching it by its dotted name
  (`import app.fixtures.load as load`), may fail the build in one order.
- **A package tried optionally by a set-aside module is said to be needed.** Inside a module
  that is set aside anyway, `try: import orjson / except ImportError` is served a stand-in for
  a package that is not installed, and the report lists it among what the module needs.
- **The other half of an import cycle, loaded before the failing line, is kept.** A fixture
  importing a module that imports it back, *before* the import that fails, leaves that module
  loaded, holding the fixture half-run, as Python leaves it; found by the scan before the
  fixture, the same module fails with it and is set aside. Import what is missing first.
- **A set-aside module must be written in Python, found on its package's path.** One with no
  code to run again — an extension module — or found only by an import hook of its own, fails
  the build.
- **Reading a dunder of a missing package fails.** `faker.__version__` at module level raises
  `AttributeError`, as for any module without it, and fails the build.
- **Every name of a missing package must be named.** `from faker import *` takes nothing from a
  stand-in: a name used after it is not defined, and fails the build.
- **A module a set-aside module makes up stays.** What its code puts in `sys.modules` is undone
  — a name it pointed elsewhere gets back what it held, and a stand-in it put there goes — but
  a module it builds itself (`types.ModuleType(...)`) and registers stays, with whatever it
  holds.
- **The bundle list itself is strict.** `config/bundles.py` may import a bundle that is not
  installed, but a bundle module of the application that imports a missing package itself — or
  a package a bundle lives in whose `__init__` does — fails the build while the list loads.
- **A namespace shared with installed packages.** A missing module under a top-level name an
  installed package also uses (`google.*`) is a module missing from an installed package: the
  build fails.
- **One scan at a time.** The finder refusing set-aside modules is the process's: the scan
  holds a lock while it inspects, and refuses only its own thread's imports. While a set-aside
  module's own code runs, its namespace sits in `sys.modules` under its name, where another
  thread reading it directly would see it.
- **Every bundle active is strict.** An environment where every listed bundle runs sets
  nothing aside: a library missing there fails the build, naming the module — and where one
  does not run, a set-aside module an active bundle would use fails it too, naming the package
  to install.

## Upgrading

What changes for an application moving to 7.0, and how to keep the old behaviour where that is
still possible: [Upgrading to 7.0](../../UPGRADING.md#xtr-dependency-injection).

## Development

Developed in the [python-xtr](https://github.com/xterr/python-xtr) monorepo, under
`packages/xtr-dependency-injection`; run the commands below from there. The
`python-xtr-dependency-injection` repository is a read-only copy, so send issues and pull
requests to the monorepo.

```sh
uv sync
uv run ruff check && uv run ruff format --check && uv run basedpyright && uv run ty check && uv run pytest
```

## License

MIT
