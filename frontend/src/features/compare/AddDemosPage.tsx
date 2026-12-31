// SPDX-License-Identifier: AGPL-3.0-only
import { Link, useNavigate, useSearchParams } from "react-router";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { PageHeading } from "@/components/PageHeading";
import { isDemoMode } from "@/demo/demoMode";
import { ExampleCard } from "@/demo/ExampleCard";
import { useHealth } from "@/layout/useHealth";
import { VoiceProblem } from "@/layout/VoiceProblem";
import { DemoSlot } from "./DemoSlot";
import { useDemos } from "./queries";
import {
  demosPath,
  playersPath,
  readSelection,
  withDemo,
  type Side,
} from "./selection";
import { useUploads } from "./uploadsContext";
import { WhereToGetDemo } from "./WhereToGetDemo";

/** Step 1: which two demos. */
export function AddDemosPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const demos = useDemos();
  const { start } = useUploads();
  const { voiceProblem } = useHealth();
  const selection = readSelection(params);

  const setDemo = (side: Side, demoId: number | undefined) => {
    // Both demos can become ready at once: start from the address as it is
    // now, not as it was when this screen was last drawn.
    const query = window.location.hash.split("?")[1];
    const latest = readSelection(new URLSearchParams(query));
    void navigate(demosPath(withDemo(latest, side, demoId)), { replace: true });
  };

  const findDemo = (id: number | undefined) =>
    demos.data?.find((demo) => demo.demo_id === id);
  const demo1 = findDemo(selection.demo1);
  const demo2 = findDemo(selection.demo2);

  return (
    <>
      <PageHeading title="Compare voices">Is it the same voice?</PageHeading>
      <p className="lead">
        Add two CS2 demos (match recordings) and pick one player in each. You’ll
        see whether the two sound like the same person.
      </p>

      {isDemoMode() && !demo1 && !demo2 ? <ExampleCard /> : null}

      <VoiceProblem>
        {demos.data?.length
          ? "You can still compare players in the demos you already added."
          : "You can still use Find a banned player."}
      </VoiceProblem>

      {demos.isError && voiceProblem ? null : demos.isError ? (
        <LoadError
          title="Your demos could not be loaded"
          error={demos.error}
          onRetry={() => void demos.refetch()}
        />
      ) : demos.isPending ? (
        <Loading>Loading your demos…</Loading>
      ) : (
        <>
          <div className="two">
            <DemoSlot
              slot="demo-1"
              title="Demo 1"
              tone="blue"
              chosen={demo1}
              demos={demos.data}
              onChange={(id) => setDemo(1, id)}
              onExtraFile={demo2 ? undefined : (file) => start("demo-2", file)}
            />
            <DemoSlot
              slot="demo-2"
              title="Demo 2"
              tone="gold"
              chosen={demo2}
              demos={demos.data}
              onChange={(id) => setDemo(2, id)}
              onExtraFile={demo1 ? undefined : (file) => start("demo-1", file)}
            />
          </div>
          <div className="actions">
            {demo1 && demo2 ? (
              <Link className="button primary" to={playersPath(selection)}>
                Choose the players
              </Link>
            ) : (
              <p className="soft">
                {demo1 || demo2
                  ? "Add the other demo to choose the players."
                  : "Once both demos are ready, you choose the players. Both in the same match? Use the same demo twice."}
              </p>
            )}
          </div>
          {demo1 && demo2 ? null : demos.data.length === 0 ? (
            <section>
              <h2>Where to get a demo</h2>
              <WhereToGetDemo />
            </section>
          ) : (
            <details className="where-to-get">
              <summary>Where to get a demo</summary>
              <WhereToGetDemo />
            </details>
          )}
        </>
      )}
    </>
  );
}
