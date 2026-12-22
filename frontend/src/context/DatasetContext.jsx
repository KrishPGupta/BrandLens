import { createContext, useContext } from "react";
import { useFetch } from "../lib/api";

const DatasetContext = createContext({ ready: false, botFilter: true, label: "", unit: "week" });
export const useDataset = () => useContext(DatasetContext);

/** What the API says about the data behind the dashboard: whether bot filtering applies, and how to describe it. */
export function DatasetProvider({ children }) {
  const { data, error } = useFetch("/api/config");
  const value = {
    ready: Boolean(data) || Boolean(error),
    unit: data?.period_unit || "week",
    botFilter: data ? data.bot_filter_enabled !== false : true,
    label: data?.data_label || (data?.data_source === "synthetic" ? "Demo data, generated for this project." : "Real data."),
  };
  return <DatasetContext.Provider value={value}>{children}</DatasetContext.Provider>;
}
