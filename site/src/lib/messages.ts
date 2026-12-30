/**
 * Every interface text, in the order: Persian, English, Arabic.
 * {name} placeholders are filled in by t().
 */
export const messages = {
  brand: ['سلامت‌بان', 'SalamatBaan', 'سلامت‌بان'],
  'meta.description': [
    'سلامت‌بان وضعیت و موقعیت نیروهای عملیاتی را لحظه‌ای نشان می‌دهد و حادثه را تا رسیدن تیم نجات هدایت می‌کند. دموی زندهٔ داشبورد را ببینید.',
    'SalamatBaan shows how and where every field worker is, live, and guides an incident until the rescue team arrives. Try the live dashboard demo.',
    'يعرض سلامت‌بان حالة وموقع كل عامل ميداني لحظة بلحظة، ويتابع الحادث حتى وصول فريق الإنقاذ. جرّب العرض الحي للوحة المراقبة.',
  ],
  'nav.demo': ['دموی زنده', 'Live demo', 'العرض الحي'],
  'nav.home': ['صفحهٔ اصلی', 'Home page', 'الصفحة الرئيسية'],
  'nav.language': ['زبان', 'Language', 'اللغة'],
  'nav.theme': [
    'تغییر حالت روشن و تاریک',
    'Switch between light and dark',
    'التبديل بين الوضع الفاتح والداكن',
  ],

  // Home page
  'hero.title': [
    'هر ثانیه، برای نجات یک جان مهم است.',
    'Every second counts when a life is at stake.',
    'كل ثانية مهمة لإنقاذ حياة.',
  ],
  'hero.body': [
    'یک قطعهٔ کوچک روی همان کلاه ایمنی که دارید. خطر را زود تشخیص می‌دهد و جای کارگر و حالش را به اتاق کنترل و تیم نجات می‌رساند.',
    'A small module on the hard hat you already have. It spots danger early and sends the worker’s location and condition to the control room and the rescue team.',
    'قطعة صغيرة تُثبَّت على خوذة السلامة التي لديكم. تكتشف الخطر مبكرًا وترسل موقع العامل وحالته إلى غرفة التحكم وفريق الإنقاذ.',
  ],
  'hero.cta': [
    'دموی داشبورد را ببینید',
    'See the dashboard demo',
    'شاهد عرض لوحة المراقبة',
  ],
  'hero.imageAlt': [
    'کارگر پالایشگاه با کلاه ایمنی که ماژول حسگر روی آن نصب شده است',
    'A refinery worker wearing a hard hat with a sensor module clipped to it',
    'عامل مصفاة يرتدي خوذة سلامة مثبّتة عليها وحدة استشعار',
  ],
  'calm.title': [
    'تا وقتی همه خوب‌اند، صفحه خاکستری است.',
    'While everyone is fine, the screen stays grey.',
    'ما دام الجميع بخير، تبقى الشاشة رمادية.',
  ],
  'calm.body': [
    'رنگ فقط یک معنی دارد: کسی به کمک نیاز دارد. مسئول شیفت لازم نیست عددها را بخواند تا بفهمد کجا را نگاه کند.',
    'Colour means one thing: someone needs help. The shift operator doesn’t have to read numbers to know where to look.',
    'للّون معنى واحد: هناك من يحتاج إلى المساعدة. لا يحتاج مسؤول الوردية إلى قراءة الأرقام ليعرف أين ينظر.',
  ],
  'pick.title': [
    'یک حادثه را انتخاب کنید و تا نجات دنبالش کنید',
    'Pick an incident and follow it to the rescue',
    'اختر حادثًا وتابعه حتى الإنقاذ',
  ],
  'pick.gas': [
    'گاز بالا می‌رود، اکسیژن خون پایین می‌آید و کارگر دیگر حرکت نمی‌کند.',
    'Gas goes up, blood oxygen goes down, and the worker stops moving.',
    'يرتفع الغاز وينخفض أكسجين الدم ويتوقف العامل عن الحركة.',
  ],
  'pick.fall': [
    'کارگری در طبقهٔ دوم زیرزمین سقوط می‌کند. اینترنتی هم در کار نیست.',
    'A worker falls on the second level underground, with no internet around.',
    'يسقط عامل في المستوى الثاني تحت الأرض حيث لا يوجد إنترنت.',
  ],
  'pick.electric': [
    'میدان الکتریکی کنار ترانسفورماتور از حد مجاز می‌گذرد.',
    'The electric field beside a transformer passes the safe limit.',
    'يتجاوز المجال الكهربائي قرب المحوّل الحد الآمن.',
  ],
  'pick.heat': [
    'هنوز هیچ عددی از حد نگذشته، اما روند بدن کارگر خطرناک است.',
    'No reading is over its limit yet, but the worker’s trend is dangerous.',
    'لم تتجاوز أي قراءة حدّها بعد، لكن مؤشرات العامل تتجه نحو الخطر.',
  ],
  'roles.title': [
    'هر کس فقط چیزی را می‌بیند که لازم دارد',
    'Everyone sees only what they need',
    'كل شخص يرى ما يحتاجه فقط',
  ],
  'roles.worker': [
    'گوشی لازم ندارد. کلاه با نور، صدا و لرزش خبر می‌دهد و یک دکمهٔ SOS دارد.',
    'No phone needed. The helmet warns with light, sound and vibration, and has one SOS button.',
    'لا يحتاج إلى هاتف. تنبّهه الخوذة بالضوء والصوت والاهتزاز، وفيها زر SOS واحد.',
  ],
  'roles.control': [
    'روی نقشه می‌بیند چه کسی، کجا و چرا در خطر است و با یک دکمه تیم را می‌فرستد.',
    'Sees on the map who is in danger, where and why, and sends the team with one button.',
    'ترى على الخريطة من في خطر وأين ولماذا، وترسل الفريق بزر واحد.',
  ],
  'roles.rescue': [
    'مسیر، علائم حیاتی لحظه‌ای و تجهیزاتی را که باید همراه ببرد دریافت می‌کند.',
    'Gets the route, live vital signs and the equipment to bring.',
    'يتلقى المسار والعلامات الحيوية المباشرة والمعدات التي يجب إحضارها.',
  ],
  'roles.officer': [
    'می‌بیند چه کسانی نزدیک خطرند و همان لحظه به کلاه‌هایشان هشدار تخلیه می‌فرستد.',
    'Sees who is near the danger and sends an evacuation warning straight to their helmets.',
    'يرى من هم بالقرب من الخطر ويرسل تحذير إخلاء إلى خوذهم فورًا.',
  ],
  'edge.offline.title': [
    'اینترنت قطع شد؟ اتاق کنترل کور نمی‌شود.',
    'Internet down? The control room can still see.',
    'انقطع الإنترنت؟ غرفة التحكم لا تفقد الرؤية.',
  ],
  'edge.offline.body': [
    'تشخیص خطر و خبررسانی روی سرور محلی سایت اجرا می‌شود. رویدادها بعد از وصل شدن اینترنت همگام می‌شوند.',
    'Detection and alerts run on a local server at your site. Events sync once the internet is back.',
    'يعمل كشف الخطر والتنبيه على خادم محلي في موقعكم. وتتم مزامنة الأحداث بعد عودة الإنترنت.',
  ],
  'edge.offline.cta': [
    'در دمو اینترنت را قطع کنید',
    'Cut the internet in the demo',
    'اقطع الإنترنت في العرض',
  ],
  'edge.helmet.title': [
    'کلاه را عوض نمی‌کنید.',
    'You keep your helmets.',
    'لا حاجة إلى تغيير الخوذ.',
  ],
  'edge.helmet.body': [
    'ماژول بدون سوراخ‌کاری روی کلاه موجود می‌نشیند و نرم‌افزار به برند کلاه یا حسگر وابسته نیست.',
    'The module fits on existing helmets without drilling, and the software isn’t tied to a helmet or sensor brand.',
    'تُثبَّت الوحدة على الخوذة الحالية دون ثقب، والبرنامج غير مرتبط بعلامة خوذة أو مستشعر محددة.',
  ],
  'contact.title': [
    'برای سایت خودتان بررسی‌اش کنیم؟',
    'Shall we look at your site?',
    'هل نبحث الأمر لموقعكم؟',
  ],
  'contact.note': [
    'آدم‌ها، سایت‌ها و عددهای این دمو ساختگی‌اند. ماژول فیزیکی در مرحلهٔ طراحی و ساخت است.',
    'The people, sites and numbers in this demo are made up. The physical module is being designed and built.',
    'الأشخاص والمواقع والأرقام في هذا العرض غير حقيقية. الوحدة المادية قيد التصميم والتصنيع.',
  ],

  // Demo guide
  'demo.title': ['دموی مانیتورینگ', 'Monitoring demo', 'عرض المراقبة'],
  'guide.pick': ['چه اتفاقی بیفتد؟', 'What should happen?', 'ماذا يحدث؟'],
  'guide.step': [
    'گام {n} از {total}',
    'Step {n} of {total}',
    'الخطوة {n} من {total}',
  ],
  'guide.alert': [
    'سلامت‌بان خطر را دید. نوبت اتاق کنترل است.',
    'SalamatBaan spotted the danger. It’s the control room’s turn.',
    'رصد سلامت‌بان الخطر. الدور على غرفة التحكم.',
  ],
  'guide.dispatched': [
    'مأموریت به گوشی تیم نجات رسید.',
    'The mission reached the rescue team’s phone.',
    'وصلت المهمة إلى هاتف فريق الإنقاذ.',
  ],
  'guide.enroute': [
    'تیم در راه است و علائم حیاتی را زنده می‌بیند.',
    'The team is on its way and sees live vital signs.',
    'الفريق في الطريق ويرى العلامات الحيوية مباشرة.',
  ],
  'guide.onsite': [
    'تیم بالای سر کارگر است.',
    'The team is with the worker.',
    'الفريق مع العامل الآن.',
  ],
  'guide.closed': [
    'تمام شد. همهٔ لحظه‌ها در گزارش ثبت شده‌اند.',
    'Done. Every moment is in the report.',
    'انتهى. كل اللحظات مسجّلة في التقرير.',
  ],
  'guide.again': ['یک حادثهٔ دیگر', 'Try another incident', 'جرّب حادثًا آخر'],
  'guide.report': ['دیدن گزارش', 'See the report', 'عرض التقرير'],
  'guide.internet': ['اینترنت سایت', 'Site internet', 'إنترنت الموقع'],

  // Actions
  'act.dispatch': ['اعزام تیم نجات', 'Send rescue team', 'إرسال فريق الإنقاذ'],
  'act.false': [
    'هشدار اشتباه بود',
    'It was a false alarm',
    'كان إنذارًا كاذبًا',
  ],
  'act.accept': ['پذیرش مأموریت', 'Accept mission', 'قبول المهمة'],
  'act.arrive': ['رسیدیم', 'We’ve arrived', 'وصلنا'],
  'act.close': ['کارگر در امان است', 'The worker is safe', 'العامل بأمان'],
  'act.evacuate': [
    'هشدار تخلیه به کلاه‌ها',
    'Warn their helmets to leave',
    'تحذير الخوذ للإخلاء',
  ],

  // Roles
  'role.control': ['اتاق کنترل', 'Control room', 'غرفة التحكم'],
  'role.rescue': ['تیم نجات', 'Rescue team', 'فريق الإنقاذ'],
  'role.officer': [
    'مسئول ایمنی شیفت',
    'Shift safety officer',
    'مسؤول سلامة الوردية',
  ],
  'role.worker': ['کلاه کارگر', 'Worker’s helmet', 'خوذة العامل'],
  'role.officerShort': ['مسئول ایمنی', 'Safety officer', 'مسؤول السلامة'],
  'role.pick': ['نمای برنامه', 'App view', 'عرض التطبيق'],

  // Hazards
  'hazard.gas': ['گاز سمی', 'Toxic gas', 'غاز سام'],
  'hazard.fall': ['سقوط', 'Fall', 'سقوط'],
  'hazard.electric': ['میدان الکتریکی', 'Electric field', 'مجال كهربائي'],
  'hazard.heat': ['گرمازدگی', 'Heat stress', 'إجهاد حراري'],
  'hazard.sos': ['دکمهٔ SOS', 'SOS button', 'زر SOS'],

  // Control room
  'site.label': ['سایت', 'Site', 'الموقع'],
  'net.online': ['اینترنت وصل است', 'Internet connected', 'الإنترنت متصل'],
  'net.offline': [
    'اینترنت قطع است؛ همه‌چیز از سرور محلی کار می‌کند',
    'Internet is down; everything runs from the local server',
    'الإنترنت مقطوع؛ كل شيء يعمل من الخادم المحلي',
  ],
  'net.queued': [
    '{n} رویداد در صف همگام‌سازی',
    '{n} events waiting to sync',
    '{n} أحداث بانتظار المزامنة',
  ],
  'tab.live': ['زنده', 'Live', 'مباشر'],
  'tab.people': ['افراد', 'People', 'الأفراد'],
  'tab.report': ['گزارش', 'Report', 'التقرير'],
  'status.calm': [
    'هر {n} نفر خوب‌اند.',
    'All {n} people are fine.',
    'جميع الأفراد الـ{n} بخير.',
  ],
  'status.alert': [
    '{name} به کمک نیاز دارد.',
    '{name} needs help.',
    '{name} بحاجة إلى المساعدة.',
  ],
  'status.coming': [
    'تیم نجات برای {name} در راه است.',
    'Rescue is on the way to {name}.',
    'فريق الإنقاذ في الطريق إلى {name}.',
  ],
  'status.onsite': [
    'تیم نجات کنار {name} است.',
    'Rescue is with {name}.',
    'فريق الإنقاذ مع {name}.',
  ],
  'status.closed': ['{name} در امان است.', '{name} is safe.', '{name} بأمان.'],
  'status.since': ['از لحظهٔ تشخیص', 'since detection', 'منذ الرصد'],
  'status.total': [
    'از تشخیص تا رسیدن تیم',
    'from detection to arrival',
    'من الرصد حتى الوصول',
  ],
  'side.calmTitle': ['کاری لازم نیست.', 'Nothing to do.', 'لا يلزم أي إجراء.'],
  'side.calmBody': [
    'برای دیدن حال هر نفر، نقطه‌اش را روی نقشه بزنید.',
    'Tap a dot on the map to see how that person is.',
    'اضغط على نقطة في الخريطة لمعرفة حالة صاحبها.',
  ],
  'side.zones': [
    'افراد در هر بخش',
    'People in each area',
    'الأفراد في كل منطقة',
  ],
  'side.back': ['بستن', 'Close', 'إغلاق'],
  'side.why': ['چرا هشدار داد؟', 'Why the alert?', 'لماذا هذا الإنذار؟'],
  'side.sure': [
    'اطمینان تشخیص: {n}٪',
    'Detection confidence: {n}%',
    'ثقة الكشف: {n}٪',
  ],
  'side.timeline': ['روند حادثه', 'Incident progress', 'مسار الحادث'],
  'map.label': [
    'نقشهٔ زندهٔ {site}',
    'Live map of {site}',
    'خريطة مباشرة: {site}',
  ],
  'map.rescue': ['تیم نجات', 'Rescue', 'الإنقاذ'],
  'map.gate': ['نقطهٔ تجمع', 'Muster point', 'نقطة التجمع'],
  'map.legendPerson': ['کارگر', 'Worker', 'عامل'],
  'map.legendAlert': ['نیازمند کمک', 'Needs help', 'يحتاج إلى المساعدة'],

  // Vital signs
  'v.hr': ['ضربان قلب', 'Heart rate', 'نبض القلب'],
  'v.spo2': ['اکسیژن خون', 'Blood oxygen', 'أكسجين الدم'],
  'v.temp': ['دمای بدن', 'Body temperature', 'حرارة الجسم'],
  'v.gas': ['گاز H₂S', 'H₂S gas', 'غاز H₂S'],
  'v.field': ['میدان الکتریکی', 'Electric field', 'المجال الكهربائي'],
  'u.hr': ['در دقیقه', 'bpm', 'في الدقيقة'],
  'u.spo2': ['٪', '%', '٪'],
  'u.temp': ['°C', '°C', '°C'],
  'u.gas': ['ppm', 'ppm', 'ppm'],
  'u.field': ['kV/m', 'kV/m', 'kV/m'],
  'v.over': ['خارج از حد', 'Past the limit', 'خارج الحد'],
  'v.changing': ['در حال تغییر', 'Changing', 'يتغيّر'],
  'v.limit': ['حد', 'Limit', 'الحد'],
  'v.moving': ['در حرکت', 'Moving', 'يتحرك'],
  'v.still': [
    '{n} ثانیه بی‌حرکت',
    'No movement for {n} s',
    'بلا حركة منذ {n} ث',
  ],
  'v.battery': ['باتری ماژول', 'Module battery', 'بطارية الوحدة'],

  // Why the engine raised the alert
  'why.gas.1': [
    'گاز H₂S از حد گذشت',
    'H₂S passed its limit',
    'تجاوز غاز H₂S حدّه',
  ],
  'why.gas.2': [
    'اکسیژن خون هم‌زمان افت کرد',
    'Blood oxygen dropped at the same time',
    'انخفض أكسجين الدم في الوقت نفسه',
  ],
  'why.gas.3': [
    'کارگر حرکت نمی‌کند',
    'The worker isn’t moving',
    'العامل لا يتحرك',
  ],
  'why.fall.1': [
    'سقوط حدود ۳ متر ثبت شد',
    'A drop of about 3 m was recorded',
    'سُجّل سقوط بنحو ٣ أمتار',
  ],
  'why.fall.2': [
    'ضربهٔ شدید به کلاه خورد',
    'The helmet took a hard impact',
    'تعرّضت الخوذة لصدمة قوية',
  ],
  'why.fall.3': [
    'بعد از ضربه حرکتی نیست',
    'No movement after the impact',
    'لا حركة بعد الصدمة',
  ],
  'why.electric.1': [
    'میدان الکتریکی از حد گذشت',
    'The electric field passed its limit',
    'تجاوز المجال الكهربائي حدّه',
  ],
  'why.electric.2': [
    'ضربان قلب نامنظم و تند شد',
    'Heartbeat became fast and irregular',
    'صار النبض سريعًا وغير منتظم',
  ],
  'why.electric.3': [
    'کارگر حرکت نمی‌کند',
    'The worker isn’t moving',
    'العامل لا يتحرك',
  ],
  'why.heat.1': [
    'دمای بدن پیوسته بالا می‌رود',
    'Body temperature keeps rising',
    'حرارة الجسم في ارتفاع مستمر',
  ],
  'why.heat.2': [
    'ضربان بدون کار سنگین بالاست',
    'Heart rate is high without heavy work',
    'النبض مرتفع دون جهد كبير',
  ],
  'why.heat.3': [
    'دما هنوز زیر حد است؛ روند خطرناک است',
    'Temperature is still under its limit; the trend is the danger',
    'الحرارة ما زالت دون الحد؛ الخطر في الاتجاه',
  ],
  'why.sos.1': [
    'کارگر خودش دکمهٔ SOS را زد',
    'The worker pressed SOS',
    'ضغط العامل زر SOS بنفسه',
  ],
  'why.sos.2': [
    'ضربان قلب بالاتر از معمول است',
    'Heart rate is higher than usual',
    'النبض أعلى من المعتاد',
  ],
  'why.sos.3': ['کارگر حرکت می‌کند', 'The worker is moving', 'العامل يتحرك'],

  // Incident phases
  'phase.alert': ['تشخیص خطر', 'Danger detected', 'رصد الخطر'],
  'phase.dispatched': ['اعزام تیم', 'Team sent', 'إرسال الفريق'],
  'phase.enroute': ['پذیرش مأموریت', 'Mission accepted', 'قبول المهمة'],
  'phase.onsite': ['رسیدن تیم', 'Team arrived', 'وصول الفريق'],
  'phase.closed': ['پایان حادثه', 'Incident closed', 'إغلاق الحادث'],

  // People
  'people.name': ['نام', 'Name', 'الاسم'],
  'people.zone': ['بخش', 'Area', 'المنطقة'],
  'people.state': ['وضعیت', 'Status', 'الحالة'],
  'people.ok': ['خوب', 'Fine', 'بخير'],
  'people.help': ['نیازمند کمک', 'Needs help', 'يحتاج إلى المساعدة'],
  'people.leaving': ['در حال تخلیه', 'Evacuating', 'قيد الإخلاء'],
  'people.show': [
    'دیدن {name} روی نقشه',
    'Show {name} on the map',
    'عرض {name} على الخريطة',
  ],

  // Report
  'report.last30': [
    '۳۰ روز گذشته · دادهٔ نمونه',
    'Last 30 days · sample data',
    'آخر ٣٠ يومًا · بيانات تجريبية',
  ],
  'report.response': [
    'میانهٔ زمان رسیدن تیم نجات',
    'Median time for rescue to arrive',
    'الوسيط لزمن وصول فريق الإنقاذ',
  ],
  'report.incidents': ['حادثه', 'Incidents', 'حوادث'],
  'report.near': ['شبه‌حادثه', 'Near misses', 'حوادث وشيكة'],
  'report.false': ['هشدار اشتباه', 'False alarms', 'إنذارات كاذبة'],
  'report.weekly': [
    'زمان رسیدن در هشت هفتهٔ گذشته',
    'Time to arrive, last eight weeks',
    'زمن الوصول خلال آخر ثمانية أسابيع',
  ],
  'report.target': ['هدف', 'Target', 'الهدف'],
  'report.week': ['هفتهٔ {n}', 'Week {n}', 'الأسبوع {n}'],
  'report.asTable': ['نمایش جدول', 'Show table', 'عرض كجدول'],
  'report.asChart': ['نمایش نمودار', 'Show chart', 'عرض كرسم'],
  'report.replay': ['بازپخش حادثه', 'Replay an incident', 'إعادة عرض حادث'],
  'report.replayHint': [
    'نوار را جابه‌جا کنید تا داده‌های آن لحظه را ببینید.',
    'Drag the slider to see the data at that moment.',
    'حرّك الشريط لرؤية بيانات تلك اللحظة.',
  ],
  'report.replayPick': ['انتخاب حادثه', 'Choose an incident', 'اختيار حادث'],
  'report.replayAt': ['لحظهٔ بازپخش', 'Replay moment', 'لحظة العرض'],
  'report.before': [
    '{n} ثانیه پیش از هشدار',
    '{n} s before the alert',
    'قبل الإنذار بـ{n} ث',
  ],
  'report.after': [
    '{n} ثانیه پس از هشدار',
    '{n} s after the alert',
    'بعد الإنذار بـ{n} ث',
  ],
  'report.log': ['ثبت رویدادها', 'Event log', 'سجل الأحداث'],
  'report.download': ['دریافت فایل CSV', 'Download CSV', 'تنزيل ملف CSV'],
  'report.time': ['زمان', 'Time', 'الوقت'],
  'report.event': ['رویداد', 'Event', 'الحدث'],

  // Event log
  'log.shift': [
    'شیفت صبح شروع شد',
    'Morning shift started',
    'بدأت وردية الصباح',
  ],
  'log.check': [
    'همهٔ ماژول‌ها بررسی شدند',
    'All modules checked',
    'تم فحص جميع الوحدات',
  ],
  'log.alert': [
    'خطر تشخیص داده شد: {hazard}، {name}',
    'Danger detected: {hazard}, {name}',
    'رُصد خطر: {hazard}، {name}',
  ],
  'log.dispatched': [
    'اتاق کنترل تیم نجات را اعزام کرد',
    'Control room sent the rescue team',
    'أرسلت غرفة التحكم فريق الإنقاذ',
  ],
  'log.enroute': [
    'تیم نجات مأموریت را پذیرفت',
    'Rescue team accepted the mission',
    'قبل فريق الإنقاذ المهمة',
  ],
  'log.onsite': [
    'تیم نجات به {name} رسید',
    'Rescue team reached {name}',
    'وصل فريق الإنقاذ إلى {name}',
  ],
  'log.closed': [
    'حادثه بسته شد؛ {name} در امان است',
    'Incident closed; {name} is safe',
    'أُغلق الحادث؛ {name} بأمان',
  ],
  'log.false': [
    'هشدار {name} اشتباه اعلام شد',
    'Alert for {name} marked as false',
    'سُجّل إنذار {name} ككاذب',
  ],
  'log.evacuate': [
    'هشدار تخلیه به کلاه‌های نزدیک فرستاده شد',
    'Evacuation warning sent to nearby helmets',
    'أُرسل تحذير إخلاء إلى الخوذ القريبة',
  ],
  'log.offline': [
    'اینترنت قطع شد؛ کار روی سرور محلی ادامه دارد',
    'Internet lost; work continues on the local server',
    'انقطع الإنترنت؛ العمل مستمر على الخادم المحلي',
  ],
  'log.synced': [
    'اینترنت وصل شد؛ رویدادها همگام شدند',
    'Internet back; events synced',
    'عاد الإنترنت؛ تمت مزامنة الأحداث',
  ],

  // Rescue app
  'rescue.ready': ['آماده‌باش', 'On standby', 'في وضع الاستعداد'],
  'rescue.readyBody': [
    'مأموریتی نیست. اگر خبری شود، همین‌جا می‌آید.',
    'No mission. If something happens, it shows up here.',
    'لا توجد مهمة. إذا حدث شيء فسيظهر هنا.',
  ],
  'rescue.waiting': [
    'اتاق کنترل در حال بررسی یک هشدار است. آماده شوید.',
    'The control room is reviewing an alert. Get ready.',
    'تراجع غرفة التحكم إنذارًا. استعدوا.',
  ],
  'rescue.mission': ['مأموریت تازه', 'New mission', 'مهمة جديدة'],
  'rescue.bring': ['همراه ببرید', 'Bring', 'أحضروا معكم'],
  'rescue.left': ['{n} متر مانده', '{n} m to go', 'بقي {n} م'],
  'rescue.here': ['به محل رسیدید', 'You’re at the location', 'أنتم في الموقع'],
  'rescue.steps': ['در محل', 'On site', 'في الموقع'],
  'rescue.done': ['مأموریت تمام شد', 'Mission complete', 'انتهت المهمة'],
  'rescue.doneBody': [
    'گزارش آن در اتاق کنترل ثبت شد.',
    'The report is saved in the control room.',
    'حُفظ التقرير في غرفة التحكم.',
  ],
  'gear.scba': ['دستگاه تنفسی', 'Breathing set', 'جهاز تنفس'],
  'gear.oxygen': ['اکسیژن', 'Oxygen', 'أكسجين'],
  'gear.stretcher': ['برانکارد', 'Stretcher', 'نقالة'],
  'gear.collar': ['گردن‌بند طبی', 'Neck collar', 'طوق للرقبة'],
  'gear.aed': ['دستگاه شوک (AED)', 'Defibrillator (AED)', 'جهاز صدمات (AED)'],
  'gear.gloves': ['دستکش عایق', 'Insulated gloves', 'قفازات عازلة'],
  'gear.cooling': ['بستهٔ خنک‌کننده', 'Cooling packs', 'كمادات تبريد'],
  'gear.water': ['آب', 'Water', 'ماء'],
  'gear.firstaid': [
    'کیف کمک‌های اولیه',
    'First-aid kit',
    'حقيبة إسعافات أولية',
  ],
  'step.gas.1': [
    'دستگاه تنفسی را پیش از ورود بزنید',
    'Put on breathing sets before entering',
    'ارتدوا أجهزة التنفس قبل الدخول',
  ],
  'step.gas.2': [
    'کارگر را به هوای پاک ببرید',
    'Move the worker to clean air',
    'انقلوا العامل إلى هواء نقي',
  ],
  'step.fall.1': [
    'محل را از خطر ریزش ایمن کنید',
    'Make the area safe from falling material',
    'أمّنوا المكان من خطر الانهيار',
  ],
  'step.fall.2': [
    'سر و گردن را ثابت نگه دارید',
    'Keep the head and neck still',
    'ثبّتوا الرأس والرقبة',
  ],
  'step.electric.1': [
    'قطع بودن برق را تأیید کنید',
    'Confirm the power is off',
    'تأكدوا من فصل الكهرباء',
  ],
  'step.electric.2': [
    'تنفس و نبض را بررسی کنید',
    'Check breathing and pulse',
    'افحصوا التنفس والنبض',
  ],
  'step.heat.1': [
    'کارگر را به سایه ببرید',
    'Move the worker into the shade',
    'انقلوا العامل إلى الظل',
  ],
  'step.heat.2': [
    'خنک کردن بدن را شروع کنید',
    'Start cooling the body',
    'ابدأوا بتبريد الجسم',
  ],
  'step.sos.1': [
    'از کارگر بپرسید چه شده است',
    'Ask the worker what happened',
    'اسألوا العامل عمّا حدث',
  ],
  'step.sos.2': [
    'آسیب‌دیدگی را بررسی کنید',
    'Check for injuries',
    'افحصوا وجود إصابات',
  ],

  // Safety officer app
  'officer.calm': ['شیفت آرام است', 'The shift is calm', 'الوردية هادئة'],
  'officer.calmBody': [
    '{n} نفر سر کارند و کسی در خطر نیست.',
    '{n} people are working and nobody is in danger.',
    '{n} أفراد في العمل ولا أحد في خطر.',
  ],
  'officer.battery': ['کمترین باتری', 'Lowest battery', 'أدنى بطارية'],
  'officer.near': [
    '{n} نفر نزدیک خطرند',
    '{n} people are near the danger',
    '{n} أفراد بالقرب من الخطر',
  ],
  'officer.safe': [
    '{n} از {total} نفر به نقطهٔ تجمع رسیدند',
    '{n} of {total} reached the muster point',
    'وصل {n} من {total} إلى نقطة التجمع',
  ],
  'officer.walking': ['در راه', 'On the way', 'في الطريق'],
  'officer.reached': ['رسید', 'Arrived', 'وصل'],

  // Helmet
  'helmet.ok': ['همه‌چیز خوب است', 'All good', 'كل شيء على ما يرام'],
  'helmet.okBody': [
    'چراغ ثابت: ماژول روشن و وصل است.',
    'Steady light: the module is on and connected.',
    'ضوء ثابت: الوحدة تعمل ومتصلة.',
  ],
  'helmet.alert': ['هشدار خطر', 'Danger warning', 'تحذير من الخطر'],
  'helmet.alertBody': [
    'چراغ چشمک‌زن، بوق و لرزش',
    'Flashing light, beep and vibration',
    'ضوء وامض وصفير واهتزاز',
  ],
  'helmet.coming': [
    'کمک در راه است',
    'Help is on the way',
    'المساعدة في الطريق',
  ],
  'helmet.comingBody': [
    'دو لرزش کوتاه یعنی پیام رسیده است.',
    'Two short vibrations mean the message got through.',
    'اهتزازان قصيران يعنيان أن الرسالة وصلت.',
  ],
  'helmet.hold': [
    'برای کمک نگه دارید',
    'Hold for help',
    'اضغط مطوّلًا لطلب المساعدة',
  ],
  'helmet.art': ['ماژول روی کلاه', 'Module on the helmet', 'الوحدة على الخوذة'],

  // Errors
  'error.missing': ['این صفحه پیدا نشد', 'Page not found', 'الصفحة غير موجودة'],
  'error.missingBody': [
    'نشانی را بررسی کنید یا به صفحهٔ اصلی برگردید.',
    'Check the address or go back to the home page.',
    'تحقق من العنوان أو عد إلى الصفحة الرئيسية.',
  ],
  'error.failed': [
    'صفحه باز نشد',
    'This page couldn’t load',
    'تعذّر تحميل الصفحة',
  ],
  'error.failedBody': [
    'دوباره امتحان کنید یا به صفحهٔ اصلی برگردید.',
    'Try again, or go back to the home page.',
    'حاول مجددًا أو عد إلى الصفحة الرئيسية.',
  ],
  'error.retry': ['دوباره امتحان کنید', 'Try again', 'حاول مجددًا'],
} as const satisfies Record<string, readonly [string, string, string]>

export type MessageKey = keyof typeof messages
