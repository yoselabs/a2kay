import { queryOptions, useQuery } from "@tanstack/react-query";
import { vOntologyUiResponse } from "@/gen/valibot.gen";
import { apiGet } from "./client";

/** Every kind as the UI draws it (`ontology_ui`, ADR 0082). The ontology changes rarely: a page keeps it a minute. */
const ontologyUiOptions = () =>
  queryOptions({
    queryKey: ["ontology_ui"],
    queryFn: ({ signal }) => apiGet("ontology_ui", vOntologyUiResponse, {}, signal),
    staleTime: 60_000,
  });

export const useOntologyUi = () => useQuery(ontologyUiOptions());
