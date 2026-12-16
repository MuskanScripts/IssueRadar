"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { SEARCH_HINT, searchAll, type SearchResults } from "@/lib/api";

const DEBOUNCE_MS = 200;
const MIN_LENGTH = 2;

type Option = { key: string; href: string; external?: boolean; label: React.ReactNode };
type Group = { title: string; options: Option[] };

/** True while someone is typing in a field, so "/" goes there instead of to search. */
function typing(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

export const searchPath = (q: string) => (q ? `/search?q=${encodeURIComponent(q)}` : "/search");

function groups(data: SearchResults): Group[] {
  return [
    {
      title: "Issues",
      options: data.issues.map((i) => ({
        key: `issue-${i.repo}-${i.number}`,
        href: `/issues/${i.repo}/${i.number}`,
        label: (
          <>
            <span className="block truncate font-semibold">{i.title}</span>
            <span className="block truncate text-xs text-ink-2">
              {i.repo} #{i.number} · {i.availability_label}
            </span>
          </>
        ),
      })),
    },
    {
      title: "Repos",
      options: data.repos.map((r) => ({
        key: `repo-${r.full_name}`,
        href: `https://github.com/${r.full_name}`,
        external: true,
        label: (
          <>
            <span className="block truncate font-semibold">{r.full_name}</span>
            <span className="block truncate text-xs text-ink-2">
              {r.open_issues} open {r.open_issues === 1 ? "issue" : "issues"}
              {r.language ? ` · ${r.language}` : ""} · opens on GitHub
            </span>
          </>
        ),
      })),
    },
    {
      title: "People",
      options: data.people.map((p) => ({
        key: `person-${p.handle}`,
        href: `/u/${p.handle}`,
        label: (
          <>
            <span className="block truncate font-semibold">{p.name ?? p.handle}</span>
            <span className="block truncate text-xs text-ink-2">@{p.handle}</span>
          </>
        ),
      })),
    },
  ].filter((g) => g.options.length > 0);
}

/** The top-bar search: results drop down as you type, grouped by kind.
 * Arrow keys move, Enter opens, Escape closes, and "/" focuses it from anywhere. */
export function SearchBox() {
  const router = useRouter();
  const pathname = usePathname();
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);

  // Start empty again after moving to another page.
  const [shownOn, setShownOn] = useState(pathname);
  if (shownOn !== pathname) {
    setShownOn(pathname);
    setText("");
    setQuery("");
    setOpen(false);
  }

  // Wait until typing pauses before asking the API.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [text]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
      if (typing(event.target)) return;
      event.preventDefault();
      field.current?.focus();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const ready = query.length >= MIN_LENGTH;
  const { data, error, isFetching } = useQuery({
    queryKey: ["search", query],
    queryFn: () => searchAll(query),
    enabled: ready,
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  });

  const found = ready && data ? groups(data) : [];
  const options: Option[] = [
    ...found.flatMap((g) => g.options),
    { key: "all", href: searchPath(text.trim()), label: "See all results" },
  ];
  const showList = open && text.trim().length >= MIN_LENGTH;
  const optionId = (i: number) => `${id}-option-${i}`;

  function go(option: Option) {
    setOpen(false);
    if (option.external) window.location.assign(option.href);
    else router.push(option.href);
  }

  function onKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((i) => (i + step + options.length) % options.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      go(options[active] ?? options[options.length - 1]);
    } else if (event.key === "Escape") {
      if (open) {
        event.preventDefault();
        setOpen(false);
        setActive(-1);
      }
    }
  }

  let index = 0;
  return (
    <div
      className="relative min-w-0 flex-1"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <form role="search" onSubmit={(event) => event.preventDefault()} className="max-w-md">
        <label htmlFor={`${id}-input`} className="sr-only">
          Search issues, repos and people
        </label>
        <input
          ref={field}
          id={`${id}-input`}
          type="search"
          role="combobox"
          autoComplete="off"
          aria-expanded={showList}
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          aria-activedescendant={showList && active >= 0 ? optionId(active) : undefined}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
          placeholder="Search issues, repos and people ( / )"
          className="w-full rounded-md border border-line bg-bg px-3 py-2 text-sm placeholder:text-ink-2"
        />
      </form>
      {showList ? (
        <div className="absolute left-0 right-0 z-30 mt-2 max-w-md rounded-md border border-line bg-surface p-1 shadow-lg sm:right-auto sm:w-[28rem]">
          <ul id={`${id}-list`} role="listbox" aria-label="Search results" className="flex flex-col">
            {found.map((group) => (
              <li key={group.title} role="presentation">
                <p
                  id={`${id}-${group.title}`}
                  className="px-3 pb-1 pt-2 text-xs font-semibold uppercase tracking-wide text-ink-2"
                >
                  {group.title}
                </p>
                <ul role="group" aria-labelledby={`${id}-${group.title}`}>
                  {group.options.map((option) => {
                    const i = index++;
                    return (
                      <SearchOption
                        key={option.key}
                        id={optionId(i)}
                        option={option}
                        active={i === active}
                        onPick={() => go(option)}
                        onHover={() => setActive(i)}
                      />
                    );
                  })}
                </ul>
              </li>
            ))}
            <SearchOption
              id={optionId(options.length - 1)}
              option={options[options.length - 1]}
              active={active === options.length - 1}
              onPick={() => go(options[options.length - 1])}
              onHover={() => setActive(options.length - 1)}
            />
          </ul>
          <p aria-live="polite" className="px-3 py-2 text-sm text-ink-2">
            {error
              ? error.message
              : !ready || (isFetching && !data)
                ? "Searching"
                : data && found.length === 0
                  ? `No matches for "${query}". ${SEARCH_HINT}`
                  : ""}
          </p>
        </div>
      ) : null}
    </div>
  );
}

function SearchOption({
  id,
  option,
  active,
  onPick,
  onHover,
}: {
  id: string;
  option: Option;
  active: boolean;
  onPick: () => void;
  onHover: () => void;
}) {
  return (
    <li id={id} role="option" aria-selected={active}>
      <Link
        href={option.href}
        tabIndex={-1}
        onClick={(event) => {
          event.preventDefault();
          onPick();
        }}
        onMouseMove={onHover}
        className={`block rounded-md px-3 py-2 text-sm ${active ? "bg-accent text-accent-ink [&_.text-ink-2]:text-accent-ink" : "hover:bg-bg"}`}
      >
        {option.label}
      </Link>
    </li>
  );
}
