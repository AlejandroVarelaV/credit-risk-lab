import { h, hydrate, type ComponentType } from "preact";
import Scenarios from "@/components/Scenarios";

export default (el: Element, props: object) => hydrate(h(Scenarios as unknown as ComponentType<object>, props), el);
