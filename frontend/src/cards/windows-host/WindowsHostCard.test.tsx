import { screen } from "@testing-library/react";
import { ApiClient } from "../../api";
import { renderCard, testInstance, vector } from "../testRender";
import { WindowsHostCard } from "./WindowsHostCard";

const client = new ApiClient({ fetch: vi.fn() });
vi.mock("../../app/session", () => ({
  useApiClient: () => client,
  useCanEditDashboards: () => true,
}));

describe("WindowsHostCard", () => {
  it("shows CPU and each drive", async () => {
    renderCard(
      client,
      WindowsHostCard,
      (query) => {
        if (query.includes("windows_cpu_time_seconds_total")) return vector([[{}, "12"]]);
        if (query.includes("windows_logical_disk_free_bytes"))
          return vector([[{ volume: "C:" }, "91"]]);
        return vector([]);
      },
      testInstance,
      { tier: "full" },
    );
    expect(await screen.findByText(/^12\s?%$/)).toBeInTheDocument();
    expect(await screen.findByText("C:")).toBeInTheDocument();
  });

  it("has no figures without data", async () => {
    renderCard(client, WindowsHostCard, () => vector([]), testInstance, { tier: "full" });
    expect(await screen.findByText(/no data/i)).toBeInTheDocument();
    expect(screen.queryByText("CPU")).not.toBeInTheDocument();
  });
});
