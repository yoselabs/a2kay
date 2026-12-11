module.exports = {
  // ADR 0099: the UI is divided into areas under src/areas/; an area imports shared, never another area.
  forbidden: [
    { name: "no-circular", severity: "error", from: {}, to: { circular: true } },
    {
      name: "no-orphans",
      severity: "error",
      from: { orphan: true, pathNot: ["^src/main\\.tsx$", "^src/gen/", "\\.d\\.ts$"] },
      to: {},
    },
    {
      name: "area-no-area",
      comment: "An area never imports another area (ADR 0099): what two areas need goes to src/shared/.",
      severity: "error",
      from: { path: "^src/areas/([^/]+)/" },
      to: { path: "^src/areas/", pathNot: "^src/areas/$1/" },
    },
    {
      name: "shared-no-areas",
      comment: "src/shared/ never imports an area or the app shell (ADR 0099): it is what they stand on.",
      severity: "error",
      from: { path: "^src/shared/" },
      to: { path: "^src/(areas|app)/" },
    },
    {
      name: "areas-no-app",
      comment: "An area never imports src/app/ (ADR 0099): the app wires areas together, not the reverse.",
      severity: "error",
      from: { path: "^src/areas/" },
      to: { path: "^src/app/" },
    },
    {
      name: "radix-only-in-shared-ui",
      comment:
        "Raw Radix primitives are imported only by the kit, src/shared/ui/ (the shadcn files): the rest of the UI uses the kit.",
      severity: "error",
      from: { pathNot: "^src/shared/ui/" },
      to: { path: "node_modules/(radix-ui|@radix-ui)/" },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsConfig: { fileName: "tsconfig.json" },
    tsPreCompilationDeps: false,
    parser: "swc",
  },
};
