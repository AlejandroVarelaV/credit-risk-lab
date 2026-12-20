import { h, hydrate, type ComponentType } from "preact";
import Curves from "@/components/Curves";

export default (el: Element, props: object) => hydrate(h(Curves as unknown as ComponentType<object>, props), el);
