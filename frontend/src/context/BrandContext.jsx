import { createContext, useContext, useEffect, useState } from "react";
import { API_URL } from "../config/site";
import { useAuth } from "./AuthContext";

const BrandContext = createContext({ brands: [], brand: null, setBrand: () => {}, offline: false });
export const useBrand = () => useContext(BrandContext);

const KEY = "brandlens.brand";
const read = () => {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
};

export function BrandProvider({ children }) {
  const { user } = useAuth();
  const [everyBrand, setEveryBrand] = useState([]);
  const [brand, setBrandState] = useState(read);
  const [offline, setOffline] = useState(false);
  const isPlatformAdmin = user?.role === "platform_admin";

  // a platform admin sees every brand; a brand admin sees only the brands on their account
  useEffect(() => {
    if (!isPlatformAdmin) return undefined;
    const controller = new AbortController();
    fetch(`${API_URL}/api/brands`, { signal: controller.signal, credentials: "include" })
      .then((res) => res.json())
      .then((d) => {
        setOffline(false);
        setEveryBrand(d.brands ?? []);
      })
      .catch((err) => {
        if (err.name !== "AbortError") setOffline(true);
      });
    return () => controller.abort();
  }, [isPlatformAdmin]);

  const brands = isPlatformAdmin ? everyBrand : user?.brands ?? [];
  const key = brands.join("|");

  useEffect(() => {
    if (brands.length && !brands.includes(brand)) setBrandState(brands[0]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const setBrand = (b) => {
    setBrandState(b);
    try {
      localStorage.setItem(KEY, b);
    } catch {
      /* private mode: selection just won't persist */
    }
  };

  return <BrandContext.Provider value={{ brands, brand: brands.includes(brand) ? brand : null, setBrand, offline }}>{children}</BrandContext.Provider>;
}
