import { redirect } from "next/navigation";

// The catalogue moved to /repos; old links still work.
export default function RepositoriesPage() {
  redirect("/repos");
}
