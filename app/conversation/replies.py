"""Replies are fixed sentences filled with facts from the database, so the model
cannot invent a promise or repeat someone else's data."""

TEXT = {
    "status": (
        "Order {order_id} ({item}) is {status}.",
        "অর্ডার {order_id} ({item}) এখন {status} অবস্থায় আছে।",
        "Order {order_id} ({item}) ekhon {status} obosthay ache."),
    "status_unknown": (
        "I can't confirm the status of order {order_id}. A team member will check and contact you.",
        "অর্ডার {order_id}-এর অবস্থা নিশ্চিত করতে পারছি না। আমাদের একজন দেখে আপনাকে জানাবেন।",
        "Order {order_id} er status confirm korte parchi na. Amader ekjon dekhe apnake janaben."),
    "cancelled": (
        "Order {order_id} is cancelled.",
        "অর্ডার {order_id} বাতিল করা হয়েছে।",
        "Order {order_id} cancel kora hoyeche."),
    "address_saved": (
        "The new address for order {order_id} is saved.",
        "অর্ডার {order_id}-এর নতুন ঠিকানা সেভ করা হয়েছে।",
        "Order {order_id} er notun thikana save kora hoyeche."),
    "need_address": (
        "Please send the full new address for order {order_id}.",
        "অর্ডার {order_id}-এর সম্পূর্ণ নতুন ঠিকানাটি পাঠান।",
        "Order {order_id} er puro notun thikana ta pathan."),
    "refused": (
        "I can't do that for order {order_id}: it is {status}. You can refuse delivery or ask for a return, or ask for a person.",
        "অর্ডার {order_id}-এর ক্ষেত্রে এটি করা সম্ভব নয়: এটি {status}। ডেলিভারি না নিতে বা রিটার্ন চাইতে পারেন, অথবা আমাদের কারও সাথে কথা বলতে পারেন।",
        "Order {order_id} er jonno eta kora jabe na: eta {status}. Delivery refuse korte ba return chaite paren, ba amader karo sathe kotha bolte paren."),
    "refund_ready": (
        "Your refund of BDT {amount} for order {order_id} is being processed. It goes back to your original payment method.",
        "অর্ডার {order_id}-এর {amount} টাকা রিফান্ড প্রক্রিয়াধীন। আপনি যেভাবে পেমেন্ট করেছিলেন সেখানেই টাকা ফেরত যাবে।",
        "Order {order_id} er {amount} taka refund process hocche. Jevabe payment korechilen sekhanei ferot jabe."),
    "refund_pending": (
        "Your refund request for order {order_id} (BDT {amount}) is waiting for a team member to approve it. If the item is damaged, please keep a photo ready.",
        "অর্ডার {order_id}-এর রিফান্ড অনুরোধ ({amount} টাকা) আমাদের একজনের অনুমোদনের অপেক্ষায় আছে। পণ্য নষ্ট হলে একটি ছবি প্রস্তুত রাখুন।",
        "Order {order_id} er refund request ({amount} taka) approval er jonno opekkhay ache. Product nosto hole ekta photo ready rakhben."),
    "refund_done": (
        "Order {order_id} has already been refunded (BDT {amount}).",
        "অর্ডার {order_id}-এর টাকা ({amount} টাকা) আগেই ফেরত দেওয়া হয়েছে।",
        "Order {order_id} er taka ({amount} taka) age-i ferot dewa hoyeche."),
    "nothing_paid": (
        "Order {order_id} is cash on delivery and nothing has been paid, so there is nothing to refund.",
        "অর্ডার {order_id} ক্যাশ অন ডেলিভারি, কোনো টাকা নেওয়া হয়নি, তাই ফেরত দেওয়ার কিছু নেই।",
        "Order {order_id} cash on delivery, kono taka neya hoyni, tai refund er kichu nei."),
    "handover": (
        "I've passed this to a team member. They will contact you on this number.",
        "বিষয়টি আমাদের একজন সদস্যের কাছে পাঠিয়েছি। তিনি এই নম্বরে আপনার সাথে যোগাযোগ করবেন।",
        "Bishoy ta amader ekjon team member er kache pathiyechi. Uni ei number e jogajog korben."),
    "not_found": (
        "I couldn't find that order for your number with this shop. Please check the order ID. I can only discuss orders placed with your own number.",
        "আপনার নম্বরে এই দোকানে এমন কোনো অর্ডার পাইনি। অর্ডার আইডি দেখে নিন। শুধু আপনার নিজের নম্বরের অর্ডার নিয়েই বলতে পারি।",
        "Apnar number e ei shop e emon kono order pelam na. Order ID check korun. Shudhu apnar nijer number er order niyei bolte pari."),
    "which_order": (
        "Which order do you mean? Your orders: {orders}.",
        "কোন অর্ডারটির কথা বলছেন? আপনার অর্ডার: {orders}।",
        "Kon order er kotha bolchen? Apnar order: {orders}."),
    "stale": (
        "This message was sent before one I have already handled, so I made no change. A team member will check it.",
        "এই মেসেজটি আপনার পরের একটি মেসেজের আগে পাঠানো, যেটি আমি আগেই দেখেছি। তাই কিছু পরিবর্তন করিনি। আমাদের একজন এটি দেখবেন।",
        "Ei message ta apnar porer ekta message er age pathano, jeta ami age-i dekhechi. Tai kichu change korini. Amader ekjon eta dekhben."),
    "warranty": (
        "The warranty is the brand's own, as printed on the box. I can't state how long it lasts.",
        "ওয়ারেন্টি ব্র্যান্ডের নিজস্ব, যা বাক্সে লেখা আছে। এর মেয়াদ আমি বলতে পারি না।",
        "Warranty ta brand er nijer, box e lekha ache. Koto din er seta ami bolte pari na."),
    "policy_quote": (
        "Here is our policy:\n{policy}",
        "আমাদের নীতিমালা:\n{policy}",
        "Amader policy:\n{policy}"),
    "other": (
        "I can help with order status, cancellation, address changes and refunds, or pass you to a person. What do you need?",
        "অর্ডারের অবস্থা, বাতিল, ঠিকানা পরিবর্তন ও রিফান্ডে সাহায্য করতে পারি, অথবা আমাদের কারও কাছে পাঠাতে পারি। কী দরকার?",
        "Order status, cancel, address change ar refund e help korte pari, ba amader karo kache pathate pari. Ki lagbe?"),
    "voice_unclear": (
        "I couldn't understand your voice message. A team member will listen to it, or you can type your question.",
        "আপনার ভয়েস মেসেজটি বুঝতে পারিনি। আমাদের একজন এটি শুনবেন, অথবা আপনি লিখে জানাতে পারেন।",
        "Apnar voice message ta bujhte parini. Amader ekjon eta shunben, ba apni likhe janate paren."),
    "photo_received": (
        "We have your photo, and the person reviewing your refund will see it.",
        "আপনার ছবিটি পেয়েছি। যিনি রিফান্ড দেখবেন তিনি ছবিটি দেখতে পাবেন।",
        "Apnar chobi ta peyechi. Jini refund dekhben tini chobi ta dekhte paben."),
    "unavailable": (
        "We received your message but can't process it right now. Nothing has changed. Please try again in a few minutes.",
        "আপনার মেসেজ পেয়েছি, কিন্তু এখন প্রসেস করতে পারছি না। কিছু পরিবর্তন হয়নি। কয়েক মিনিট পরে আবার চেষ্টা করুন।",
        "Apnar message peyechi, kintu ekhon process korte parchi na. Kichu change hoyni. Koyek minute por abar try korun."),
}
_COLUMN = {"en": 0, "bn": 1, "banglish": 2}


def say(key: str, language: str, **facts) -> str:
    return TEXT[key][_COLUMN[language]].format(**facts)
