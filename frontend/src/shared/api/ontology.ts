import { queryOptions, useQuery } from "@tanstack/react-query";
import { OntologyUiResponse } from "@/gen/valibot";
import { apiGet } from "./client";

/** Every kind as the UI draws it (`ontology_ui`, ADR 0082). The ontology changes rarely: a page keeps it a minute. */
const ontologyUiOptions = () =>
  queryOptions({
    queryKey: ["ontology_ui"],
    queryFn: ({ signal }) => apiGet("ontology_ui", OntologyUiResponse, {}, signal),
    staleTime: 60_000,
  });

export const useOntologyUi = () => useQuery(ontologyUiOptions());
