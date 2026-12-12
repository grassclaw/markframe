# ripgrep (rg)

ripgrep is a line-oriented search tool that recursively searches the current directory for a regex pattern.

## Architecture

ripgrep walks directories in parallel, filters ignored/hidden/binary files using `.gitignore`, scans matching files using Rust's finite-automata regex engine with SIMD literal optimizations, and prints `file:line:col` matches.

## Defaults

- Ignore files: Respects `.gitignore`, `.ignore`, and `.rgignore` (override: `--no-ignore`)
- Hidden & binary: Skips dotfiles and binary files automatically (override: `--hidden` / `-a`)
- File types: Built-in language globs like `-t rust` or `-T json` (`--type-list`)
- Regex engine: Linear-time Rust regex (`-P` enables optional PCRE2)

## Quick Start

```sh
rg "fn main" -t rust
rg -n --hidden --glob '!.git' "TODO"
```

Repository: https://github.com/BurntSushi/ripgrep
