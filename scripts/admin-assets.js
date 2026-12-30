import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";

// Tests use the installed Django widgets. CI and containers can supply a static directory.
const admin = process.env.DJANGO_ADMIN_STATIC || execFileSync("python", [
  "-c", "import django, pathlib; print(pathlib.Path(django.__file__).parent / 'contrib/admin/static/admin')",
], { encoding: "utf8" }).trim();

export const vendor = (path) => readFileSync(join(admin, path), "utf8");
export const resource = (path) => readFileSync(new URL("../resources/" + path, import.meta.url), "utf8");
