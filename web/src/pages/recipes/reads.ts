// What more than one of the recipe pages reads.

import { ask } from "@/api/ask";
import { api } from "@/api/client";

/** The recipes this person made in Finjan. */
export const readMade = (profile_id: string) =>
  ask(api.GET("/api/v1/profiles/{profile_id}/made-recipes", { params: { path: { profile_id } } }));
