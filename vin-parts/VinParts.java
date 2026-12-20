import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

/** Object-oriented prototype. All vehicles, parts and prices are synthetic. */
public class VinParts {
    static final String DEMO_VIN = "XTA00000000000001";
    static final String DEMO_CATEGORY = "front-pads";
    static final Pattern VIN_PATTERN = Pattern.compile("[A-HJ-NPR-Z0-9]{17}");

    enum Status {
        INVALID_VIN("VIN должен содержать 17 латинских букв и цифр без I, O, Q."),
        UNKNOWN_VIN("В учебном каталоге нет записи с этим VIN."),
        NEEDS_VEHICLE_DETAILS("Уточните конфигурацию автомобиля."),
        INVALID_CATEGORY("Выберите конечную категорию из каталога."),
        INVALID_QUANTITY("Количество должно быть целым положительным числом."),
        NO_CONFIRMED_FITMENT("В этой категории нет подтверждённой совместимости."),
        NO_AVAILABLE_OFFER("Совместимые позиции найдены, но нет нужного количества."),
        OFFER_NOT_SELECTED("Предложение отсутствует в результатах этого поиска."),
        OFFER_CHANGED("Цена или срок изменились. Повторите поиск."),
        OK("Предложения найдены."),
        ORDER_CREATED("Заказ создан.");
        final String message;
        Status(String message) { this.message = message; }
    }

    static final class Vehicle {
        final String configuration;
        Vehicle(String configuration) { this.configuration = configuration; }
    }

    static final class Category {
        final String name;
        final String parent;
        final boolean leaf;
        Category(String name, String parent, boolean leaf) {
            this.name = name; this.parent = parent; this.leaf = leaf;
        }
    }

    static final class Part {
        final String brand;
        final String article;
        final String category;
        Part(String brand, String article, String category) {
            this.brand = brand; this.article = article; this.category = category;
        }
    }

    static final class Fitment {
        final String configuration;
        final String part;
        final boolean confirmed;
        Fitment(String configuration, String part, boolean confirmed) {
            this.configuration = configuration; this.part = part;
            this.confirmed = confirmed;
        }
    }

    /** Subclasses define the source and the resulting order status. */
    static abstract class Offer {
        final String id;
        final String part;
        final long priceKop;
        final int days;
        private int available;
        Offer(String id, String part, long priceKop, int available, int days) {
            if (priceKop < 0 || available < 0 || days < 0) {
                throw new IllegalArgumentException("Отрицательные условия предложения");
            }
            this.id = id; this.part = part; this.priceKop = priceKop;
            this.available = available; this.days = days;
        }
        abstract String source();
        abstract String orderStatus();
        int available() { return available; }
        void allocate(int quantity) {
            if (quantity < 1 || quantity > available) {
                throw new IllegalArgumentException("Недостаточно товара");
            }
            available -= quantity;
        }
    }

    static final class WarehouseOffer extends Offer {
        WarehouseOffer(String id, String part, long priceKop, int available) {
            super(id, part, priceKop, available, 0);
        }
        @Override String source() { return "склад"; }
        @Override String orderStatus() { return "зарезервирован"; }
    }

    static final class SupplierOffer extends Offer {
        SupplierOffer(String id, String part, long priceKop, int available, int days) {
            super(id, part, priceKop, available, days);
        }
        @Override String source() { return "поставщик"; }
        @Override String orderStatus() { return "ожидает поставки"; }
    }

    /** Immutable copy of the offer terms at search time. */
    static final class OfferSnapshot {
        final String id;
        final String part;
        final String source;
        final long priceKop;
        final int available;
        final int days;
        OfferSnapshot(Offer offer) {
            id = offer.id; part = offer.part; source = offer.source();
            priceKop = offer.priceKop; available = offer.available(); days = offer.days;
        }
        boolean matches(Offer offer) {
            return part.equals(offer.part) && source.equals(offer.source())
                && priceKop == offer.priceKop && days == offer.days;
        }
    }

    static final class SearchResult {
        final Status status;
        final String vin;
        final String vehicle;
        final int quantity;
        final List<OfferSnapshot> offers;
        private SearchResult(Status status, String vin, String vehicle,
                             int quantity, List<OfferSnapshot> offers) {
            this.status = status; this.vin = vin; this.vehicle = vehicle;
            this.quantity = quantity;
            this.offers = Collections.unmodifiableList(new ArrayList<>(offers));
        }
    }

    static final class Order {
        final int id;
        final String vin;
        final String offer;
        final int quantity;
        final long priceKop;
        final int days;
        final long totalKop;
        final String status;
        Order(int id, SearchResult selection, Offer offer) {
            this.id = id; vin = selection.vin; this.offer = offer.id;
            quantity = selection.quantity; priceKop = offer.priceKop;
            days = offer.days; totalKop = Math.multiplyExact(priceKop, (long) quantity);
            status = offer.orderStatus();
        }
    }

    static final class OrderResult {
        final Status status;
        final Order order;
        OrderResult(Status status, Order order) { this.status = status; this.order = order; }
    }

    /** Services depend on this interface rather than on a concrete storage class. */
    interface CatalogRepository {
        Vehicle vehicle(String vin);
        String configurationName(String id);
        Category category(String id);
        Part part(String id);
        List<String> compatibleParts(String configuration, String category);
        List<Offer> offersFor(String part);
        Offer offer(String id);
        int nextOrderId();
        void saveOrder(Order order);
    }

    static final class InMemoryCatalog implements CatalogRepository {
        final Map<String, Vehicle> vehicles = new HashMap<>();
        final Map<String, String> configurations = new HashMap<>();
        final Map<String, Category> categories = new HashMap<>();
        final Map<String, Part> parts = new HashMap<>();
        final Map<String, Offer> offers = new LinkedHashMap<>();
        final Map<List<String>, List<String>> fitmentIndex = new HashMap<>();
        final Map<String, List<Offer>> offerIndex = new HashMap<>();
        final List<Order> orders = new ArrayList<>();
        InMemoryCatalog() {
            vehicles.put(DEMO_VIN, new Vehicle("C1"));
            vehicles.put("XTA00000000000002", new Vehicle("C2"));
            vehicles.put("XTA00000000000003", new Vehicle(null));
            configurations.put("C1", "Учебный автомобиль, конфигурация 1");
            configurations.put("C2", "Учебный автомобиль, конфигурация 2");
            categories.put("brakes", new Category("Тормозная система", null, false));
            categories.put(DEMO_CATEGORY, new Category("Передние колодки", "brakes", true));
            categories.put("rear-pads", new Category("Задние колодки", "brakes", true));
            parts.put("P1", new Part("Учебный бренд", "DEMO-A1", DEMO_CATEGORY));
            parts.put("P2", new Part("Учебный бренд", "DEMO-B1", DEMO_CATEGORY));
            parts.put("P3", new Part("Учебный бренд", "DEMO-C1", "rear-pads"));
            List<Fitment> fitments = Arrays.asList(
                new Fitment("C1", "P1", true), new Fitment("C1", "P2", false),
                new Fitment("C1", "P3", true), new Fitment("C2", "P2", true));
            for (Fitment f : fitments) {
                if (f.confirmed) {
                    List<String> key = Arrays.asList(f.configuration, parts.get(f.part).category);
                    fitmentIndex.computeIfAbsent(key, k -> new ArrayList<>()).add(f.part);
                }
            }
            addOffer(new WarehouseOffer("O1", "P1", 350000, 2));
            addOffer(new SupplierOffer("O2", "P1", 310000, 5, 3));
            addOffer(new WarehouseOffer("O3", "P2", 260000, 3));
            addOffer(new WarehouseOffer("O4", "P3", 180000, 0));
        }
        private void addOffer(Offer offer) {
            offers.put(offer.id, offer);
            offerIndex.computeIfAbsent(offer.part, k -> new ArrayList<>()).add(offer);
        }
        @Override public Vehicle vehicle(String vin) { return vehicles.get(vin); }
        @Override public String configurationName(String id) { return configurations.get(id); }
        @Override public Category category(String id) { return categories.get(id); }
        @Override public Part part(String id) { return parts.get(id); }
        @Override public List<String> compatibleParts(String configuration, String category) {
            return fitmentIndex.getOrDefault(Arrays.asList(configuration, category),
                                            Collections.emptyList());
        }
        @Override public List<Offer> offersFor(String part) {
            return offerIndex.getOrDefault(part, Collections.emptyList());
        }
        @Override public Offer offer(String id) { return offers.get(id); }
        @Override public int nextOrderId() { return orders.size() + 1; }
        @Override public void saveOrder(Order order) { orders.add(order); }
    }

    static final class SelectionService {
        private final CatalogRepository catalog;
        SelectionService(CatalogRepository catalog) { this.catalog = catalog; }
        SearchResult search(String rawVin, String category, int quantity) {
            String entered = rawVin == null ? "" : rawVin.strip();
            String vin = entered.toUpperCase(Locale.ROOT);
            Status status;
            String vehicleName = null;
            List<OfferSnapshot> available = new ArrayList<>();
            Vehicle vehicle = catalog.vehicle(vin);
            Category selectedCategory = catalog.category(category);
            if (!entered.chars().allMatch(c -> c < 128) || !VIN_PATTERN.matcher(vin).matches()) {
                status = Status.INVALID_VIN;
            } else if (vehicle == null) {
                status = Status.UNKNOWN_VIN;
            } else if (vehicle.configuration == null) {
                status = Status.NEEDS_VEHICLE_DETAILS;
            } else {
                vehicleName = catalog.configurationName(vehicle.configuration);
                if (selectedCategory == null || !selectedCategory.leaf) {
                    status = Status.INVALID_CATEGORY;
                } else if (quantity < 1) {
                    status = Status.INVALID_QUANTITY;
                } else {
                    List<String> compatible = catalog.compatibleParts(vehicle.configuration, category);
                    for (String part : compatible) {
                        for (Offer offer : catalog.offersFor(part)) {
                            if (offer.available() >= quantity) available.add(new OfferSnapshot(offer));
                        }
                    }
                    available.sort(Comparator.comparingLong((OfferSnapshot o) -> o.priceKop)
                        .thenComparingInt(o -> o.days).thenComparing(o -> o.id));
                    status = compatible.isEmpty() ? Status.NO_CONFIRMED_FITMENT
                        : available.isEmpty() ? Status.NO_AVAILABLE_OFFER : Status.OK;
                }
            }
            return new SearchResult(status, vin, vehicleName, quantity, available);
        }
    }

    /** Single-process prototype; allocation and saving are not a database transaction. */
    static final class OrderService {
        private final CatalogRepository catalog;
        OrderService(CatalogRepository catalog) { this.catalog = catalog; }
        OrderResult placeOrder(SearchResult selection, String offerId) {
            OfferSnapshot snapshot = selection.offers.stream()
                .filter(o -> o.id.equals(offerId)).findFirst().orElse(null);
            if (selection.status != Status.OK || snapshot == null) {
                return new OrderResult(Status.OFFER_NOT_SELECTED, null);
            }
            Offer current = catalog.offer(offerId);
            if (current == null || current.available() < selection.quantity) {
                return new OrderResult(Status.NO_AVAILABLE_OFFER, null);
            }
            if (!snapshot.matches(current)) return new OrderResult(Status.OFFER_CHANGED, null);
            Order order = new Order(catalog.nextOrderId(), selection, current);
            current.allocate(selection.quantity);
            catalog.saveOrder(order);
            return new OrderResult(Status.ORDER_CREATED, order);
        }
    }

    static String rub(long kop) { return String.format(Locale.ROOT, "%d,%02d руб.", kop / 100, kop % 100); }

    static void check(boolean condition, String name) {
        if (!condition) throw new AssertionError(name);
    }

    static void selfTest() {
        InMemoryCatalog catalog = new InMemoryCatalog();
        SelectionService search = new SelectionService(catalog);
        OrderService ordering = new OrderService(catalog);
        SearchResult result = search.search(DEMO_VIN, DEMO_CATEGORY, 1);
        check(result.status == Status.OK && result.offers.size() == 2, "compatible offers");
        check(result.offers.get(0).id.equals("O2") && result.offers.get(1).id.equals("O1"), "sort");
        check(search.search("123", DEMO_CATEGORY, 1).status == Status.INVALID_VIN, "invalid VIN");
        check(search.search("XTA00000000000009", DEMO_CATEGORY, 1).status == Status.UNKNOWN_VIN, "unknown VIN");
        check(search.search("XTA00000000000003", DEMO_CATEGORY, 1).status == Status.NEEDS_VEHICLE_DETAILS, "configuration");
        check(search.search("XTA00000000000002", "rear-pads", 1).status == Status.NO_CONFIRMED_FITMENT, "fitment");
        check(search.search(DEMO_VIN, "rear-pads", 1).status == Status.NO_AVAILABLE_OFFER, "zero stock");
        check(search.search(DEMO_VIN, DEMO_CATEGORY, 6).status == Status.NO_AVAILABLE_OFFER, "quantity");
        check(search.search(DEMO_VIN, DEMO_CATEGORY, 0).status == Status.INVALID_QUANTITY, "zero quantity");
        check(search.search(DEMO_VIN, "brakes", 1).status == Status.INVALID_CATEGORY, "parent category");
        check(search.search("xta00000000000001", DEMO_CATEGORY, 1).status == Status.OK, "normalization");
        check(search.search("XTA0000000000000ı", DEMO_CATEGORY, 1).status == Status.INVALID_VIN, "non-ASCII");
        check(ordering.placeOrder(result, "O3").status == Status.OFFER_NOT_SELECTED, "unselected offer");
        OrderResult warehouse = ordering.placeOrder(result, "O1");
        check(warehouse.status == Status.ORDER_CREATED && warehouse.order.totalKop == 350000
            && warehouse.order.status.equals("зарезервирован") && catalog.offer("O1").available() == 1, "warehouse order");
        check(ordering.placeOrder(result, "O1").status == Status.ORDER_CREATED, "second allocation");
        check(ordering.placeOrder(result, "O1").status == Status.NO_AVAILABLE_OFFER, "stock exhausted");
        OrderResult supplier = ordering.placeOrder(result, "O2");
        check(supplier.status == Status.ORDER_CREATED && supplier.order.status.equals("ожидает поставки"), "supplier order");
        catalog.offers.put("O2", new SupplierOffer("O2", "P1", 320000, 4, 3));
        int count = catalog.orders.size();
        check(ordering.placeOrder(result, "O2").status == Status.OFFER_CHANGED
            && catalog.orders.size() == count && catalog.offer("O2").available() == 4, "stale terms");
        InMemoryCatalog separate = new InMemoryCatalog();
        SearchResult two = new SelectionService(separate).search(DEMO_VIN, DEMO_CATEGORY, 2);
        OrderResult multi = new OrderService(separate).placeOrder(two, "O1");
        check(multi.order.totalKop == 700000 && separate.offer("O1").available() == 0, "multiple units");
        System.out.println("Внутренние проверки пройдены: 19.");
    }

    public static void main(String[] args) {
        if (args.length == 1 && args[0].equals("--self-test")) { selfTest(); return; }
        String vin = DEMO_VIN, category = DEMO_CATEGORY, buy = null;
        int quantity = 1;
        for (int i = 0; i < args.length; i++) {
            String key = args[i];
            if (key.equals("--help")) {
                System.out.println("java VinParts [--vin VIN] [--category front-pads|rear-pads] [--quantity N] [--buy O1|O2]");
                System.out.println("java VinParts --self-test");
                return;
            }
            if (!Arrays.asList("--vin", "--category", "--quantity", "--buy").contains(key)
                    || i + 1 >= args.length) {
                System.err.println("Неизвестный параметр или отсутствует значение: " + key);
                System.exit(2);
            }
            String value = args[++i];
            switch (key) {
                case "--vin": vin = value; break;
                case "--category": category = value; break;
                case "--buy": buy = value; break;
                case "--quantity":
                    try { quantity = Integer.parseInt(value); }
                    catch (NumberFormatException ex) {
                        System.err.println(Status.INVALID_QUANTITY.message);
                        System.exit(2);
                    }
                    break;
                default: throw new IllegalStateException(key);
            }
        }
        CatalogRepository catalog = new InMemoryCatalog();
        SearchResult result = new SelectionService(catalog).search(vin, category, quantity);
        System.out.println(result.status.message);
        if (result.vehicle != null) System.out.println("Автомобиль: " + result.vehicle);
        for (OfferSnapshot offer : result.offers) {
            Part part = catalog.part(offer.part);
            System.out.println(offer.id + " | " + part.brand + " " + part.article + " | "
                + rub(offer.priceKop) + " | " + offer.source + " | " + offer.available
                + " шт. | " + offer.days + " дн.");
        }
        if (buy != null) {
            OrderResult placed = new OrderService(catalog).placeOrder(result, buy);
            System.out.println(placed.status.message);
            if (placed.order != null) System.out.println("Заказ № " + placed.order.id + " | "
                + placed.order.status + " | " + rub(placed.order.totalKop));
        }
    }
}
