---
name: xtr-dependency-injection
description: How to build and run an application on the xtr kernel and container — Kernel, the BUNDLES list, @configure functions, env() placeholders, parameters, @as_service and the injection markers, boot and shutdown hooks, units of work, testing and the debug commands. Use when writing or changing an application's kernel.py, bundles.py or config/ modules; adding or removing an xtr package; registering, aliasing, decorating or qualifying a service; injecting a parameter, an environment variable, a Sequence, a Mapping or a ServiceLocator; wiring a console, worker or FastAPI entry point; a service is not found, a bundle is installed but does nothing, a scoped service is refused, or a config value is a placeholder instead of a value.
---

# xtr-dependency-injection

A kernel that decides what goes into the container, in which order, and for which
environment. Each library ships one bundle; the application lists the bundles it wants, marks
its own classes `@as_service`, and configures everything in Python.

Writing a bundle for a library is a different job: load the skill
`xtr-dependency-injection-bundle-authoring`.

## Quick reference

| Want | Write |
| --- | --- |
| The kernel | `kernel = Kernel(__package__)` in `app/kernel.py` |
| Activate a bundle | `BUNDLES = {XBundle: {"all": True}}` in `app/config/bundles.py` |
| Configure a bundle | `@configure` in `app/config/<bundle>.py`, returning its config type |
| Configure for one environment | a module in `app/config/packages/<env>/`, or `@when("<env>")` |
| Register a class | `@as_service` (also `lifetime=`, `qualifier=`) |
| Inject a service | a plain annotated parameter in a service; `Injected[T]` in a hook, command, handler or route |
| Inject a qualified one | `Annotated[T, Target("smtp")]` |
| Inject a parameter | `Annotated[str, Autowire(param="kernel.name")]` |
| Inject a variable | `Annotated[int, Autowire(env="int:PORT")]` |
| Read a variable in config | `env("SMTP_HOST")`, `env("PORT", int, default=25)` |
| Run code at startup | `@on_boot` / `@on_shutdown` |
| Fill or empty a cache | a service inheriting `CacheWarmerInterface` / `CacheClearerInterface`; boot warms a cold cache once, `cache:warmup` / `cache:clear` on demand |
| Share a scope | `async with unit_of_work(container) as unit:` |
| Read the served request | `request: Request` in a route, `Injected[ServerRequestInterface]` in a route or service |
| Boot it | `kernel.run(main)`, `await kernel.boot()`, or `setup(app, kernel)` for HTTP |
| Check it | `debug:bundles`, `debug:config`, `debug:container`; a slow start: `debug:boot` |

Imports come from `xtr_dependency_injection`; a bundle and its config come from
`<package>.bundle`.

## Application layout

```
app/
├── kernel.py        the Kernel recipe — the one line every entry point shares
├── config/
│   ├── bundles.py   BUNDLES: the root bundles, per environment
│   ├── packages/    one @configure module per bundle, plus @parameters
│   │   └── dev/     an environment folder: imported in dev only, after the rest
│   └── routes/      the route resources setup() serves (xtr-http-kernel)
├── __main__.py      the console entry point
├── web/app.py       the HTTP entry point (xtr-http-kernel)
└── …                one package per concern; every module is scanned
```

```python
# app/kernel.py
from xtr_dependency_injection import Kernel

kernel = Kernel(__package__, allowed_envs=("dev", "test", "prod"), exclude=(".web.app",))
```

`Kernel(...)` does no work: it stores a recipe, and every `build()` is independent.
`__package__` names the application package once, from inside it; `kernel.py` run as a script
has none, and the kernel refuses it with `InvalidArgumentError`. The package is
`kernel.package`, also `KernelInterface.package` and the `kernel.package` parameter. The
environment comes from `APP_ENV` (default `dev`), debug from `APP_DEBUG` (default: on for
`dev` and `test`; any other environment is debug-off, and one the kernel does not name warns
once).
`exclude` adds to `DEFAULT_EXCLUDES` (tests, `conftest`, `__main__`); a pattern starting with
`.` is relative to the package, and `default_excludes=False` drops the defaults. Other
arguments: `name`, `bundles`, `resources`, `environ`, `allowed_envs`.

A package inside the application that a listed bundle names in its `resources` is left out of
the application's scan wherever that bundle is not active, so it needs no `exclude`; where the
bundle is active, the application's scan walks it as any other. Where a listed bundle is not
active — disabled for the environment, or not installed, as in a deployment without development
dependencies — a module needing a package that is not installed (a fixtures bundle, a fake-data
library) is
**set aside**: nothing it defines is registered, the scan report lists it, and
`SetAsideModuleUsedError` fails the build if anything would use it. Where every listed bundle is
active, nothing is set aside. See the README's *Development-only packages*.

A subpackage of `app/config/packages/` or `app/config/routes/` is an **environment folder**:
imported only in the environment it is named after, after every common module, so its
`@configure` functions win over the common ones. Configure a bundle listed for `dev` only in
`app/config/packages/dev/` — production does not install its package and never imports that
folder. With `allowed_envs`, a folder named after no allowed environment is an
`UnknownEnvironmentFolderError`.

```python
# app/config/bundles.py
from xtr_console.bundle import ConsoleBundle
from xtr_logging.bundle import LoggingBundle

BUNDLES = {
    LoggingBundle: {"all": True},
    ConsoleBundle: {"all": True},
    DebugBundle: {"dev": True, "test": True},
}
```

**Installing a package activates nothing.** A bundle is active because it is listed here, or
because an active bundle requires it. An environment named explicitly beats `"all"`, so
`{"all": True, "prod": False}` is everywhere but prod.

A development-only bundle, `DebugBundle` above, is imported and listed like any other. Where
its package is not installed — a deployment that leaves the dev dependencies out — and its flags
leave it inactive, the kernel stands it in and never needs it: `debug:bundles` shows it
`env_disabled` under its `"module:Class"`. Active there, the build raises `MissingBundleError`.
So never give a development tool's bundle `{"all": True}`, and never import its package from
application code.

Entry points, all on the same kernel:

```python
raise SystemExit(kernel.run(console))  # console: boot, call, shut down, exit code
async with await kernel.boot() as booted:
    ...  # a script or a worker
setup(app, kernel)  # HTTP — from xtr_http_kernel
```

`build()` compiles, `boot()` also runs bundle boots and `@on_boot`, `run(main)` does both and
returns `main`'s exit code. Load `.env` files with xtr-dotenv at the entry point, before the
kernel is built. For the HTTP side read the `xtr-http-kernel` skill.

To reach the request being served, take the framework's own `request: Request` in a route, or
`Injected[ServerRequestInterface]` — a plain `ServerRequestInterface` parameter in a service —
for the request as a message: that interface comes from `xtr-http-message-contracts` and is
registered by xtr-http-kernel. It belongs to one request, so the container refuses a singleton
that depends on it while it compiles (`ContainerCompilationError ... Singletons can only depend
on other singletons.`).

`current_connection()`, from `xtr_dependency_injection.integration.fastapi`, is not for
application code: it is the seam an integration package's per-request factory reads to get the
framework's own request object, the one the body and the parsed form are cached on, so the
request a service receives shares those reads. If you call it anyway: only from a
`lifetime="scoped"` or transient service, or a factory of one — a singleton is built once for
the application's life and would hand every later request the connection of the one that
happened to build it. It stays readable until the request's scope closes, which is after the
response has gone out, so a background task still reads it; on a socket route it is the
`WebSocket`; outside a served request it raises `FastapiIntegrationError`.

## Register a service

```python
from xtr_dependency_injection import as_alias, as_service


@as_service
class Mailer:
    def send(self, body: str) -> str: ...


@as_alias(Mailer, qualifier="smtp")
@as_service
class SmtpMailer(Mailer): ...
```

- Registration is opt-in: an unmarked class is never a service.
- Services are keyed by `(type, qualifier)`. `@as_alias(Base, qualifier=...)` makes a class
  reachable under another type, and puts it in that type's collections.
- `@as_service(lifetime="scoped" | "transient")` for a per-unit or per-call instance. A
  factory function carries the decorator too, including an async generator whose code after
  `yield` is the cleanup.
- Gate a class with `@when("prod")` / `@when_not("dev")`, never its alias — `@as_alias` is
  unconditional. `@exclude` keeps a helper out of the scan.

## Inject

```python
from collections.abc import Sequence
from typing import Annotated

from xtr_dependency_injection import Autowire, Injected, ServiceLocator, Target, as_service


@as_service
class Reporter:
    def __init__(
        self,
        mailer: Mailer,  # by type
        smtp: Annotated[Mailer, Target("smtp")],  # by qualifier
        env: Annotated[str, Autowire(param="kernel.environment")],
        port: Annotated[int, Autowire(env="int:PORT")],
        rules: Sequence[PricingRule],  # every tagged service, ordered
        handlers: ServiceLocator[Handler],  # lazy, by name
    ) -> None: ...


@on_boot
async def warm(cache: Injected[Cache]) -> None: ...
```

In a constructor or factory a bare type is enough. Everywhere a library calls *your* callable
— a hook, a console command, a message handler, a route — a container parameter must carry a
marker (`Injected[T]`, `Target(q)`, `Autowire(param=/env=)`); a bare type there is a
command-line argument or an HTTP parameter. `Target` beside `Autowire(param=/env=)` is
refused.

More, including `Sequence` / `Mapping` / `ServiceLocator`, decoration, `@remove_if_missing`
and `bind_callable`: [references/services-and-injection.md](references/services-and-injection.md).

## Configure a bundle

```python
# app/config/packages/mail.py
from dataclasses import replace

from xtr_dependency_injection import configure, env, when
from acme_mail.bundle import MailConfig


@configure  # base: replaces the bundle's default
def mail() -> MailConfig:
    return MailConfig(host="smtp.internal")


@configure  # transform: receives the current value
@when("prod")
def mail_prod(config: MailConfig) -> MailConfig:
    return replace(config, host=env("SMTP_HOST"), port=env("SMTP_PORT", int, default=25))
```

`env()` returns a **placeholder**, never a value: the variable is read when a service needing
it is built. Parameters come from `@parameters` functions and are injected by name; a string
in a config or a parameter may hold `%other.parameter%`, and a literal percent sign is `%%`.
The whole of it: [references/configuration-and-env.md](references/configuration-and-env.md).

## Boot, shut down, and units of work

```python
from xtr_dependency_injection import Injected, on_boot, on_shutdown, unit_of_work


@on_boot(priority=100)
async def warm_cache(cache: Injected[Cache]) -> None: ...


@on_shutdown
async def flush(sink: Injected[Sink]) -> None: ...
```

Boot runs every bundle's boot, then `@on_boot` by priority; shutdown is the reverse. A failed
boot shuts down what already booted. A **sync** hook can only receive services the container
builds synchronously — anything behind an async factory (every logger, the console
application) needs `async def`.

A unit of work is one scope everything done for one message, request or command shares:

```python
async with unit_of_work(container) as unit:
    session = await unit.get(Session)  # the same instance for everything in this unit
```

`current_unit_of_work()` returns the open one, or `None`. Scoped and transient services exist
only inside a scope; `container.get()` refuses them.

## Testing

```python
from xtr_dependency_injection.testing import boot_for_test

async with await boot_for_test(kernel, overrides={Mailer: FakeMailer()}) as booted:
    greeter = await booted.container.get(Greeter)
```

- `boot_for_test(kernel, env="test", overrides=...)` builds for `test`, installs the
  overrides before any boot hook runs, and boots. A key is a type or a `(type, qualifier)` pair.
- Opt into the `booted_kernel` and `container` fixtures from `conftest.py` with
  `pytest_plugins = ["xtr_dependency_injection.testing.pytest_plugin"]`, and override the
  `xtr_kernel` fixture to return your kernel. Async tests need anyio's plugin and
  `@pytest.mark.anyio`; pytest-asyncio strict mode is unsupported.
- To swap services in a served application, `apply_overrides(compiled, overrides)` before the
  kernel is attached.

Details and the HTTP recipe: [references/testing.md](references/testing.md).

## Adding or removing an xtr package

1. Open that package's own skill, or its README section **Use in an application**, and follow
   its steps in order — install it as its *Install* step says, list the bundle in `BUNDLES`
   — a sync lists every recipe's bundles, even one another bundle also requires — add the
   `@configure` module, set the variables, add the `.gitignore` lines. Most xtr packages do
   not depend on the container: the application installs `xtr-dependency-injection` beside
   them, and any other xtr package a bundle integrates with likewise — never as an extra.
2. Do not invent steps it does not list, and do not expect an installed package to wire
   itself.
3. Confirm with `debug:bundles`: the bundle reads `active`, and nothing you meant to activate
   is sitting under **Installed, not active**.
4. Removing is the same section read backwards, ending with `uv remove`.

## Errors

Every error derives from `DependencyInjectionError`. The ones an application meets:

| Message or error | Fix |
| --- | --- |
| `<Owner>.<param> needs <Type>, which is not a registered service` (`ContainerCompilationError`) | Mark `<Type>` `@as_service`, alias it with `@as_alias`, or check the qualifier `<Type>['q']` the message names |
| `ServiceResolutionError` saying *scope mismatch* | A scoped or transient service asked of the root container: resolve it inside `unit_of_work(container)`, from an injected parameter, or with `bind_callable(..., per_call_scope=True)` |
| `ServiceResolutionError` caused by `MissingEnvironmentVariableError` | The variable is unset; set it, or give `env()` a `default=` |
| `MissingBundleError` | A required bundle is absent, excluded or disabled for this environment — or a listed one is active here and its package is not installed: install it, or narrow its flags |
| `UnknownConfigTypeError` | The `@configure` function returns a type no active bundle owns — list its bundle |
| `ConflictingConfigProvidersError` | Two base providers for one config. Write a transform (take the config as a parameter) instead of a second base |
| `ParameterConflictError` / `ParameterNotFoundError` | One parameter leaf set twice / `%name%` names a parameter nothing sets |
| `EnvPlaceholderError` | A placeholder used as a real value while building — typically `if env(...)` |
| `InvalidEnvironmentError` | `APP_ENV` is outside `allowed_envs` |
| `UnknownEnvironmentFolderError` | A folder in `config/packages/` or `config/routes/` is not named after an allowed environment — rename it, or move its modules up |
| `SetAsideModuleUsedError` | A module needing a package this deployment did not install defines something used — a service, a hook, a class an active bundle registers: install the package, or stop importing it from that module |

The full list, and what each diagnostic command prints:
[references/diagnostics-and-errors.md](references/diagnostics-and-errors.md).

## Do not

- Do not inject `ContainerInterface` to go fishing. Declare what you need: a type,
  `Sequence[T]`, `Mapping[Hashable, T]`, or `ServiceLocator[T]` for a lazy lookup by name.
- Do not import `wireup`. The engine stays behind `ContainerInterface`;
  `xtr_dependency_injection.integration.wireup` exists only for an application that builds its
  own container by hand.
- Do not put an annotation the container reads under `if TYPE_CHECKING:` — constructors,
  factories, hooks, commands, handlers, routes and config fields are read at runtime.
- Do not resolve a scoped or transient service from the root container, and do not let a
  singleton depend on one; pass it as an argument instead.
- Do not read `os.environ` while the kernel builds, and do not branch on an `env()`
  placeholder — it stands for a variable nobody has read yet.
- Do not expect an installed package to activate itself; list its bundle.
- Do not configure one bundle from another application module by hand; one `@configure`
  function per bundle, in `app/config/`.
- Do not import a development-only package (`xtr_maker`) from a module directly under
  `app/config/packages/`: every environment imports it, and production fails to start. Use
  `app/config/packages/dev/`.
