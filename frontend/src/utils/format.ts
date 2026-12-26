export function formatEnvironmentLabel(env: string): string {
  if (!env) {
    return "Unknown";
  }
  return env.charAt(0).toUpperCase() + env.slice(1).toLowerCase();
}
