import { h, hydrate, type ComponentType } from "preact";
import TileMap from "@/components/TileMap";

export default (el: Element, props: object) => hydrate(h(TileMap as unknown as ComponentType<object>, props), el);
