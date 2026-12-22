"use client";

import { useParams } from "next/navigation";
import { Study } from "@/components/Study";

export default function StudyDeck() {
  const { id } = useParams<{ id: string }>();
  return <Study key={id} deckId={id} />;
}
