import type { Tri } from '@/lib/i18n'
import type { MessageKey } from '@/lib/messages'

/**
 * Every made-up site, person and number in the demo lives here.
 * Replace this module with real data when the local server is connected.
 */

export type SiteId = 'refinery' | 'mine' | 'substation'
export type Hazard = 'gas' | 'fall' | 'electric' | 'heat' | 'sos'
export type VitalKey = 'hr' | 'spo2' | 'temp' | 'gas' | 'field'
export type Point = readonly [x: number, y: number]

export type ZoneLook =
  | 'tanks'
  | 'columns'
  | 'machines'
  | 'pipes'
  | 'building'
  | 'open'
  | 'towers'
  | 'transformers'
  | 'tunnel'

export type Zone = {
  id: string
  name: Tri
  look: ZoneLook
  x: number
  y: number
  w: number
  h: number
}

export type Worker = {
  id: string
  name: Tri
  zone: string
  at: Point
  battery: number
}

export type Site = {
  id: SiteId
  name: Tri
  zones: Zone[]
  workers: Worker[]
  hazards: { hazard: Hazard; workerId: string }[]
  vitals: VitalKey[]
  rescueBase: Point
  muster: Point
  /** People travel along a road (shared y) or down a shaft (shared x). */
  via: { y: number } | { x: number }
}

/** Persian and Arabic share a script; only two letter shapes differ. */
function person(
  id: string,
  fa: string,
  en: string,
  zone: string,
  x: number,
  y: number,
  battery: number,
): Worker {
  const ar = fa.replaceAll('ی', 'ي').replaceAll('ک', 'ك')
  return { id, name: [fa, en, ar], zone, at: [x, y], battery }
}

function zone(
  id: string,
  look: ZoneLook,
  name: Tri,
  x: number,
  y: number,
  w: number,
  h: number,
): Zone {
  return { id, look, name, x, y, w, h }
}

export const SITES: Record<SiteId, Site> = {
  refinery: {
    id: 'refinery',
    name: ['پالایشگاه کرانه', 'Karaneh Refinery', 'مصفاة كرانة'],
    zones: [
      zone(
        'tanks',
        'tanks',
        ['مخازن', 'Tank farm', 'الخزانات'],
        30,
        30,
        230,
        190,
      ),
      zone(
        'distill',
        'columns',
        ['تقطیر', 'Distillation', 'التقطير'],
        285,
        30,
        230,
        190,
      ),
      zone(
        'comp',
        'machines',
        ['کمپرسورها', 'Compressors', 'الضواغط'],
        540,
        30,
        230,
        190,
      ),
      zone(
        'control',
        'building',
        ['اتاق کنترل', 'Control room', 'غرفة التحكم'],
        30,
        290,
        200,
        180,
      ),
      zone(
        'pipes',
        'pipes',
        ['محوطهٔ لوله', 'Pipe yard', 'ساحة الأنابيب'],
        255,
        290,
        270,
        180,
      ),
      zone(
        'muster',
        'open',
        ['نقطهٔ تجمع', 'Muster point', 'نقطة التجمع'],
        550,
        290,
        220,
        180,
      ),
    ],
    workers: [
      person('r1', 'آرش نیک‌فر', 'Arash Nikfar', 'comp', 668, 142, 81),
      person('r2', 'مریم صدرایی', 'Maryam Sadraei', 'comp', 582, 196, 74),
      person('r3', 'یونس بهرامی', 'Younes Bahrami', 'comp', 742, 92, 66),
      person('r4', 'حامد رستمی', 'Hamed Rostami', 'comp', 740, 194, 92),
      person('r5', 'سارا دلاوری', 'Sara Delavari', 'distill', 320, 182, 58),
      person('r6', 'فرهاد معینی', 'Farhad Moeini', 'distill', 402, 190, 87),
      person('r7', 'ناصر جلالی', 'Naser Jalali', 'distill', 486, 100, 71),
      person('r8', 'لیلا طاهری', 'Leila Taheri', 'tanks', 208, 122, 95),
      person('r9', 'بهنام شریف', 'Behnam Sharif', 'tanks', 60, 188, 63),
      person('r10', 'داوود کریمی', 'Davoud Karimi', 'tanks', 145, 196, 79),
      person('r11', 'امیر سلطانی', 'Amir Soltani', 'pipes', 390, 372, 84),
      person('r12', 'نرمین یوسفی', 'Narmin Yousefi', 'pipes', 292, 438, 69),
      person('r13', 'رضا فتوحی', 'Reza Fotouhi', 'pipes', 482, 428, 47),
      person('r14', 'هانیه ملکی', 'Hanieh Maleki', 'control', 184, 372, 90),
    ],
    hazards: [
      { hazard: 'gas', workerId: 'r1' },
      { hazard: 'heat', workerId: 'r11' },
      { hazard: 'sos', workerId: 'r8' },
    ],
    vitals: ['hr', 'spo2', 'temp', 'gas'],
    rescueBase: [112, 430],
    muster: [660, 395],
    via: { y: 255 },
  },
  mine: {
    id: 'mine',
    name: ['معدن شب‌کوه', 'Shabkuh Mine', 'منجم شبكوه'],
    zones: [
      zone(
        'surface',
        'open',
        ['سطح زمین', 'Surface', 'السطح'],
        30,
        24,
        740,
        86,
      ),
      zone(
        'l1',
        'tunnel',
        ['تراز ۱', 'Level 1', 'المستوى ١'],
        60,
        150,
        680,
        78,
      ),
      zone(
        'l2',
        'tunnel',
        ['تراز ۲', 'Level 2', 'المستوى ٢'],
        60,
        268,
        680,
        78,
      ),
      zone(
        'l3',
        'tunnel',
        ['تراز ۳', 'Level 3', 'المستوى ٣'],
        60,
        386,
        680,
        78,
      ),
    ],
    workers: [
      person('m1', 'جواد ایرانمنش', 'Javad Iranmanesh', 'l2', 218, 318, 77),
      person('m2', 'سلمان زارعی', 'Salman Zarei', 'l2', 300, 318, 82),
      person('m3', 'مهتاب رحیمی', 'Mahtab Rahimi', 'l2', 520, 318, 68),
      person('m4', 'عباس نوروزی', 'Abbas Norouzi', 'l2', 612, 318, 91),
      person('m5', 'قاسم مرادی', 'Ghasem Moradi', 'l3', 566, 436, 73),
      person('m6', 'تورج امینی', 'Touraj Amini', 'l3', 480, 436, 54),
      person('m7', 'سمیه هاشمی', 'Somayeh Hashemi', 'l3', 240, 436, 86),
      person('m8', 'یاسر بلوچی', 'Yaser Balouchi', 'l1', 250, 200, 80),
      person('m9', 'نادر اسدی', 'Nader Asadi', 'l1', 500, 200, 62),
      person('m10', 'کیان سهرابی', 'Kian Sohrabi', 'l1', 600, 200, 94),
      person('m11', 'رویا نجفی', 'Roya Najafi', 'surface', 330, 82, 89),
    ],
    hazards: [
      { hazard: 'fall', workerId: 'm1' },
      { hazard: 'gas', workerId: 'm5' },
      { hazard: 'sos', workerId: 'm9' },
    ],
    vitals: ['hr', 'spo2', 'temp', 'gas'],
    rescueBase: [560, 82],
    muster: [190, 82],
    via: { x: 400 },
  },
  substation: {
    id: 'substation',
    name: ['پست برق مهرگان', 'Mehregan Substation', 'محطة مهركان الكهربائية'],
    zones: [
      zone(
        'line',
        'towers',
        ['خطوط ورودی', 'Incoming lines', 'الخطوط الواردة'],
        30,
        26,
        740,
        140,
      ),
      zone(
        'trans',
        'transformers',
        ['ترانسفورماتورها', 'Transformers', 'المحوّلات'],
        30,
        192,
        440,
        140,
      ),
      zone(
        'switch',
        'machines',
        ['کلیدخانه', 'Switchgear', 'مفاتيح القطع'],
        500,
        192,
        270,
        140,
      ),
      zone(
        'control',
        'building',
        ['اتاق کنترل', 'Control room', 'غرفة التحكم'],
        30,
        376,
        300,
        96,
      ),
      zone(
        'muster',
        'open',
        ['نقطهٔ تجمع', 'Muster point', 'نقطة التجمع'],
        360,
        376,
        410,
        96,
      ),
    ],
    workers: [
      person('s1', 'شهرام وکیلی', 'Shahram Vakili', 'trans', 318, 300, 83),
      person('s2', 'الهام قاسمی', 'Elham Ghasemi', 'trans', 176, 304, 76),
      person('s3', 'منصور عابدی', 'Mansour Abedi', 'trans', 440, 238, 59),
      person('s4', 'فریبا سعیدی', 'Fariba Saeidi', 'trans', 60, 304, 88),
      person('s5', 'کاوه رسولی', 'Kaveh Rasouli', 'line', 485, 112, 70),
      person('s6', 'مسعود حیدری', 'Masoud Heydari', 'line', 236, 132, 93),
      person('s7', 'نسرین عزیزی', 'Nasrin Azizi', 'line', 650, 134, 65),
      person('s8', 'بابک شفیعی', 'Babak Shafiei', 'switch', 636, 308, 78),
      person('s10', 'مینا توکلی', 'Mina Tavakoli', 'switch', 720, 250, 72),
      person('s9', 'طاهر انصاری', 'Taher Ansari', 'control', 262, 438, 91),
    ],
    hazards: [
      { hazard: 'electric', workerId: 's1' },
      { hazard: 'fall', workerId: 's5' },
      { hazard: 'sos', workerId: 's8' },
    ],
    vitals: ['hr', 'spo2', 'temp', 'field'],
    rescueBase: [120, 440],
    muster: [566, 434],
    via: { y: 354 },
  },
}

export const SITE_IDS = Object.keys(SITES) as SiteId[]

export const isSiteId = (value: unknown): value is SiteId =>
  SITE_IDS.some((id) => id === value)

type HazardInfo = {
  /** Readings that moved, most telling first. */
  signals: VitalKey[]
  /** Where each reading is heading while the worker is in danger. */
  target: Partial<Record<VitalKey, number>>
  still: boolean
  confidence?: number
  gear: MessageKey[]
  steps: MessageKey[]
  why: MessageKey[]
}

export const HAZARDS: Record<Hazard, HazardInfo> = {
  gas: {
    signals: ['gas', 'spo2', 'hr'],
    target: { gas: 41, spo2: 85, hr: 128 },
    still: true,
    confidence: 97,
    gear: ['gear.scba', 'gear.oxygen', 'gear.stretcher'],
    steps: ['step.gas.1', 'step.gas.2'],
    why: ['why.gas.1', 'why.gas.2', 'why.gas.3'],
  },
  fall: {
    signals: ['hr'],
    target: { hr: 119, spo2: 94 },
    still: true,
    confidence: 94,
    gear: ['gear.collar', 'gear.stretcher', 'gear.firstaid'],
    steps: ['step.fall.1', 'step.fall.2'],
    why: ['why.fall.1', 'why.fall.2', 'why.fall.3'],
  },
  electric: {
    signals: ['field', 'hr'],
    target: { field: 14.6, hr: 147, spo2: 91 },
    still: true,
    confidence: 96,
    gear: ['gear.aed', 'gear.gloves', 'gear.stretcher'],
    steps: ['step.electric.1', 'step.electric.2'],
    why: ['why.electric.1', 'why.electric.2', 'why.electric.3'],
  },
  heat: {
    signals: ['temp', 'hr'],
    target: { temp: 38.3, hr: 134, spo2: 95 },
    still: false,
    confidence: 89,
    gear: ['gear.cooling', 'gear.water', 'gear.firstaid'],
    steps: ['step.heat.1', 'step.heat.2'],
    why: ['why.heat.1', 'why.heat.2', 'why.heat.3'],
  },
  sos: {
    signals: ['hr'],
    target: { hr: 118 },
    still: false,
    gear: ['gear.firstaid', 'gear.stretcher'],
    steps: ['step.sos.1', 'step.sos.2'],
    why: ['why.sos.1', 'why.sos.2', 'why.sos.3'],
  },
}

/** Demo thresholds. A real site sets its own. */
export const LIMITS: Record<VitalKey, number> = {
  hr: 140,
  spo2: 90,
  temp: 38.5,
  gas: 10,
  field: 10,
}

export const DECIMALS: Record<VitalKey, number> = {
  hr: 0,
  spo2: 0,
  temp: 1,
  gas: 1,
  field: 1,
}

/** 10:42:00, the moment the demo opens. */
export const START_TIME = 38520

export type PastIncident = {
  hazard: Hazard
  workerId: string
  alertAt: number
}

/** One finished incident per site, so the report is never empty. */
export const EARLIER: Record<SiteId, PastIncident> = {
  refinery: { hazard: 'heat', workerId: 'r13', alertAt: 33262 },
  mine: { hazard: 'gas', workerId: 'm7', alertAt: 31147 },
  substation: { hazard: 'fall', workerId: 's6', alertAt: 34809 },
}

export const REPORT: Record<
  SiteId,
  {
    response: number
    incidents: number
    near: number
    falseShare: number
    weekly: number[]
  }
> = {
  refinery: {
    response: 143,
    incidents: 7,
    near: 19,
    falseShare: 6.4,
    weekly: [214, 203, 188, 192, 171, 158, 149, 137],
  },
  mine: {
    response: 226,
    incidents: 4,
    near: 13,
    falseShare: 8.1,
    weekly: [318, 301, 307, 274, 259, 241, 233, 218],
  },
  substation: {
    response: 118,
    incidents: 2,
    near: 8,
    falseShare: 5.3,
    weekly: [176, 181, 160, 149, 151, 132, 124, 113],
  },
}

export const RESPONSE_TARGET: Record<SiteId, number> = {
  refinery: 180,
  mine: 240,
  substation: 150,
}
