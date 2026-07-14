// Ambient declarations for side-effect CSS imports (e.g. third-party stylesheets
// like "@xyflow/react/dist/style.css"). Next.js declares local `*.css` modules for
// CSS Modules, but bare side-effect imports still need this.
declare module "*.css";
