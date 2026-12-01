"use client";

// Browser-only: load with next/dynamic(..., { ssr: false }).
import { useEffect, useRef } from "react";

import { Map as MapLibreMap, Marker, NavigationControl, OSM_STYLE } from "@/lib/maplibre";

interface Props {
  value: { lat: number; lon: number } | null;
  onChange: (point: { lat: number; lon: number }) => void;
  initialCenter: { lat: number; lon: number };
  initialZoom: number;
}

export default function LocationPicker({ value, onChange, initialCenter, initialZoom }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const markerRef = useRef<Marker | null>(null);
  const onChangeRef = useRef(onChange);

  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);

  useEffect(() => {
    if (!containerRef.current) return;
    const map = new MapLibreMap({
      container: containerRef.current,
      style: OSM_STYLE,
      center: [initialCenter.lon, initialCenter.lat],
      zoom: initialZoom,
      attributionControl: { compact: false },
    });
    map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    map.on("click", (e) => {
      onChangeRef.current({ lat: Number(e.lngLat.lat.toFixed(6)), lon: Number(e.lngLat.lng.toFixed(6)) });
    });
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      markerRef.current = null;
    };
    // The map is created once; later center changes are not needed for picking.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!value) {
      markerRef.current?.remove();
      markerRef.current = null;
      return;
    }
    if (!markerRef.current) {
      markerRef.current = new Marker({ color: "#F37021" }).setLngLat([value.lon, value.lat]).addTo(map);
    } else {
      markerRef.current.setLngLat([value.lon, value.lat]);
    }
  }, [value]);

  return <div ref={containerRef} className="h-72 w-full overflow-hidden rounded-lg border border-slate-300" />;
}
