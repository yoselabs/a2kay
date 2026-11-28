// Types for the vendored d3-force.js (3.0.0): only the surface simulate.js uses. The bundle itself is not type-checked.
// Node fields are open: simulate.js keeps its own bookkeeping (radius, held, fixed) on the simulated nodes.
export interface SimNode { [key: string]: any; x?: number; y?: number; fx?: number | null; fy?: number | null }
type Accessor<T> = (n: any) => T;
export interface Force { [key: string]: any }
export interface LinkForce extends Force {
  id(fn: Accessor<string>): this;
  distance(d: number): this;
  links(links: object[]): this;
}
export interface Simulation {
  force(name: string, force: Force): this;
  alphaDecay(v: number): this;
  velocityDecay(v: number): this;
  on(event: string, fn: () => void): this;
  nodes(nodes: object[]): this;
  tick(n?: number): this;
  stop(): this;
  restart(): this;
  alpha(v: number): this;
  alphaTarget(v: number): this;
}
export function forceSimulation(nodes?: object[]): Simulation;
export function forceLink(links?: object[]): LinkForce;
export function forceManyBody(): Force & { strength(v: number | Accessor<number>): any; distanceMax(v: number): any; theta(v: number): any };
export function forceCollide(r: number | Accessor<number>): Force & { iterations(n: number): any };
export function forceX(x: number | Accessor<number>): Force & { strength(v: number | Accessor<number>): any };
export function forceY(y: number | Accessor<number>): Force & { strength(v: number | Accessor<number>): any };
