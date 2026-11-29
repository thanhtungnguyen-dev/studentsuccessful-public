import type { CurrentUser } from "../api/client";

/** The dashboard opens straight to Home; profile setup is offered there, never forced. */
export function postAuthDestination(user: CurrentUser): "/" {
  void user;
  return "/";
}
