export interface NavItem {
  to: string;
  label: string;
  roleScope: "SHARED" | "IO" | "ADMIN";
}
