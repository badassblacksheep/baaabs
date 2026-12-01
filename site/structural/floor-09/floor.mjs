import {IN} from '../modular-07/backbone.mjs';
import {compareRoadConfigurations} from '../road-08/road.mjs';
import {wingGeometry,wingSupports,eventGuard} from './wings.mjs';

export function foldingFloor(ctx,rev8,shape) {
  const base=compareRoadConfigurations(ctx,rev8);
  const {design,frame,material}=ctx;
  const [front,rear]=frame.deckBoundsM;
  const half=frame.deckWidthIn*IN/2, pitch=rev8.joistPitchIn*IN;
  const [tubeWidth,tubeDepth,wall]=design.deck.frameSectionIn.map(v=>v*IN);
  const [stockWidth,leafLength]=design.deck.stockSheetIn.map(v=>v*IN);
  const surface=base.modes.decked.topIn*IN,thickness=design.deck.plyThicknessIn*IN;
  const layout={front,rear,guard:shape.guard,begin:front+shape.wingStartBay*pitch,end:rear-shape.wingEndInsetBays*pitch,
    half,surface,support:shape.supportDisplay,tubeWidth,
    girder:frame.members.find(m=>m.name===rev8.edgeGirder),joist:frame.members.find(m=>m.name===rev8.joistSection),
    reach:shape.wingProjectionIn*IN,pitch,leafLength,thickness,tubeDepth};
  const originalEnd=shape.extendLastLeaf ? rear-shape.previousEndInsetBays*pitch : layout.end;
  const leavesPerSide=Math.round((originalEnd-layout.begin)/leafLength);
  if(Math.abs(layout.begin+leavesPerSide*leafLength-originalEnd)>1e-7 || layout.end<originalEnd)
    throw Error('Original wing stations do not align with the stock leaf length');
  layout.stations=Array.from({length:leavesPerSide+1},(_,i)=>layout.begin+i*leafLength);
  if(shape.extendLastLeaf)layout.stations[leavesPerSide]=originalEnd;
  layout.leafEdges=[...layout.stations];
  layout.leafEdges[leavesPerSide]=shape.extendLastLeaf ? layout.end : layout.stations[leavesPerSide-1]+leafLength;
  if(layout.end-originalEnd>1e-7)layout.stations.push(layout.end);
  if(!(front<=layout.begin &&
      layout.end<=rear && layout.reach>0 && layout.reach<=stockWidth && leavesPerSide>0 &&
      layout.stations.at(-1)-layout.stations.at(-2)>tubeWidth)) throw Error('Invalid footprint');
  const folded=wingGeometry(layout,0,false);
  const tubeArea=tubeWidth*tubeDepth-(tubeWidth-2*wall)*(tubeDepth-2*wall);
  const length=items=>items.reduce((sum,i)=>sum+Math.hypot(...i.points[0].map((v,j)=>v-i.points[1][j])),0);
  const lbPerM=tubeArea*material.densityKgM3/0.45359237;
  const fixedArea=base.areaFt2;
  const wingArea=2*(layout.end-layout.begin)*layout.reach/0.3048**2;
  const wingFrameLb=length(folded)*lbPerM;
  const steelLb=base.modes.open.installedLb+wingFrameLb;
  const deckedLb=steelLb+(fixedArea+wingArea)*design.deck.plyLbFt2;
  return {base,layout,leavesPerSide,fixedArea,wingArea,steelLb,deckedLb,
    wingFrameLb,wingPlyLb:wingArea*design.deck.plyLbFt2,
    stockCore:base.deck.plyStock,stockWings:Math.ceil(2*(layout.end-layout.begin)/(leafLength*Math.floor(stockWidth/layout.reach+1e-8))-1e-9)};
}

export function floorAssembly(study, degrees, fitted) {
  const {base,layout}=study;
  const core=base.modes[fitted?'decked':'open'].items;
  const leaves=wingGeometry(layout,degrees,fitted);
  const supports=wingSupports(layout,degrees===90);
  const guard=degrees===90 && fitted ? eventGuard(layout) : [];
  return [...core,...leaves,...supports,...guard];
}
