"use client";

import { useMemo, useState, type ReactNode } from "react";
import { Icon } from "./Icon";

export type Column<T> = {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  sortValue?: (row: T) => number | string | null;
  align?: "left" | "right";
  /** Hide on narrow screens when the row turns into a card. */
  hideOnMobile?: boolean;
  width?: string;
};

type SortState = { key: string; direction: "asc" | "desc" } | null;

/**
 * Sortable table. Below 760px each row renders as a labelled card using
 * `data-label`, so wide tables stay readable on phones.
 */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  onRowClick,
  selectedKey,
  initialSort = null,
  caption,
  empty,
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  selectedKey?: string | null;
  initialSort?: SortState;
  caption: string;
  empty?: ReactNode;
}) {
  const [sort, setSort] = useState<SortState>(initialSort);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const column = columns.find((item) => item.key === sort.key);
    if (!column?.sortValue) return rows;
    const factor = sort.direction === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const left = column.sortValue!(a);
      const right = column.sortValue!(b);
      if (left === right) return 0;
      if (left === null) return 1;
      if (right === null) return -1;
      return left > right ? factor : -factor;
    });
  }, [rows, columns, sort]);

  function toggle(key: string) {
    setSort((current) =>
      current?.key === key ? { key, direction: current.direction === "asc" ? "desc" : "asc" } : { key, direction: "desc" },
    );
  }

  if (rows.length === 0 && empty) return <>{empty}</>;

  return (
    <div className="table-wrap">
      <table className="data-table">
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr>
            {columns.map((column) => {
              const active = sort?.key === column.key;
              return (
                <th
                  key={column.key}
                  scope="col"
                  style={{ width: column.width }}
                  className={`${column.align === "right" ? "align-right" : ""} ${column.hideOnMobile ? "hide-mobile" : ""}`}
                  aria-sort={active ? (sort!.direction === "asc" ? "ascending" : "descending") : undefined}
                >
                  {column.sortValue ? (
                    <button type="button" className={`th-sort ${active ? "active" : ""}`} onClick={() => toggle(column.key)}>
                      {column.header}
                      <Icon name="chevronDown" size={12} className={active && sort!.direction === "asc" ? "flip" : ""} />
                    </button>
                  ) : (
                    column.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => {
            const key = rowKey(row);
            const interactive = Boolean(onRowClick);
            return (
              <tr
                key={key}
                className={`${interactive ? "interactive" : ""} ${selectedKey === key ? "selected" : ""}`}
                onClick={interactive ? () => onRowClick!(row) : undefined}
                onKeyDown={
                  interactive
                    ? (event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          onRowClick!(row);
                        }
                      }
                    : undefined
                }
                tabIndex={interactive ? 0 : undefined}
                aria-selected={interactive ? selectedKey === key : undefined}
              >
                {columns.map((column) => (
                  <td
                    key={column.key}
                    data-label={column.header}
                    className={`${column.align === "right" ? "align-right" : ""} ${column.hideOnMobile ? "hide-mobile" : ""}`}
                  >
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
