# Keep decisions independent of the runtime

The same decisions must be reproducible during live operation, failure simulation and
historical replay. The core consumes ordered events and produces state and, when
needed, descriptions of effects; only the runtime reads clocks, performs I/O or
launches processes. This costs an explicit event boundary but makes failures
reproducible without recreating the original fleet.
