// Types generated from apps/api's OpenAPI schema. Regenerate with: npm run gen -w @harvest/shared
import type { components, paths } from './api'

export type { components, paths }
type S = components['schemas']

export type User = S['UserOut']
export type Me = S['MeOut']
export type TokenResponse = S['TokenOut']
export type RescueCase = S['CaseOut']
export type CaseDetail = S['CaseDetail']
export type RescuePlan = S['PlanOut']
export type PlanLine = S['PlanLine']
export type Shipment = S['ShipmentOut']
export type Offer = S['OfferOut']
export type Buyer = S['BuyerOut']
export type Farmer = S['FarmerOut']
export type FpoOverview = S['Overview']
export type CostSettings = S['CostSettings']
export type LotHistory = S['LotHistory']
export type Receipt = S['Receipt']
export type Reliability = S['Reliability']

/** Realtime events pushed over WS /ws */
export type RealtimeEvent =
  | { event: 'ready'; data: { rooms: string[] } }
  | { event: 'plan.updated'; data: { planId: string; caseId: string; version: number; trigger: string; net: number; baseline: number; feasible: boolean; status: string; previous?: unknown } }
  | { event: 'buyer.cancelled'; data: { caseId: string; shipmentId: string; buyerName?: string; reason: string } }
  | { event: 'offer.created'; data: { offerId: string; buyerId: string; crop: string; capacityKg: number } }
  | { event: 'shipment.updated'; data: { shipmentId: string; caseId: string; caseNo?: string; status: string; kg: number } }
