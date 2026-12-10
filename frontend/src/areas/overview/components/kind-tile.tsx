import { Link } from "@tanstack/react-router";
import { Stamp } from "@/shared/components/stamp";
import { relativeDay } from "@/shared/lib/time";
import type { KindTile } from "../lib/tiles";

const COUNT = new Intl.NumberFormat("en-US");

/** The grid of kinds that hold entities, each a link to the kind's list; the kinds with none fold into one disclosure. */
export function KindTiles({ tiles, empty, now }: { tiles: KindTile[]; empty: string[]; now: Date }) {
  return (
    <>
      <div className="kgrid">
        {tiles.map((tile) => (
          <Link key={tile.name} to="/k/$kind" params={{ kind: tile.name }} className="ktile">
            <Stamp kind={tile.name} />
            <b className="name">{tile.name}</b>
            <span className="n">{COUNT.format(tile.count)}</span>
            <small className="line">
              {[tile.group, tile.shape, tile.lastWrite ? relativeDay(tile.lastWrite, now) : null]
                .filter(Boolean)
                .join(" · ")}
            </small>
          </Link>
        ))}
      </div>
      {empty.length ? (
        <details className="fold">
          <summary className="sum">{`${empty.length} empty ${empty.length === 1 ? "kind" : "kinds"}`}</summary>
          <ul className="names">
            {empty.map((name) => (
              <li key={name}>
                <Link to="/k/$kind" params={{ kind: name }} className="fk">
                  {name}
                </Link>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </>
  );
}
