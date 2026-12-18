# 15. Frozen Codebase

This folder preserves the Fall 2026 MD-Gooey source code. Each component is stored as ordinary files in the documentation repository. The commit IDs identify the original versions.

## Follow a simulation

1. [md-gooey](md-gooey/) (`38460ce`) provides the web interface where users configure and submit GROMACS simulations.
2. [API-Database-Test](API-Database-Test/) (`b1c6bb5`) defines how Neon stores simulation versions and controls access. See [migrations](API-Database-Test/migrations/) for the database schema and functions.
3. [md-queuey](md-queuey/) (`ded998d`) reserves one submitted simulation at a time, runs GROMACS, and reports progress and results to Neon.

Start with each component’s `src/` folder to browse the implementation. For setup instructions, see the [database README](API-Database-Test/README.md) and [worker README](md-queuey/README.md). The [project manual](../README.md) explains how to use the web interface.
