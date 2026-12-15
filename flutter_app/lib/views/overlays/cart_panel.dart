import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../viewmodels/app_scope.dart';
import '../../viewmodels/cart_view_model.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';
import '../common/svg_icon.dart';

/// `.cmp-cart__wrapper`: "Your Cart" flyout with empty state, quantity
/// stepper, delete and order summary.
class CartPanel extends StatelessWidget {
  const CartPanel({super.key, required this.onClose});

  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final cart = AppScope.of(context).cart;
    return ColoredBox(
      color: AppColors.white,
      child: SafeArea(
        child: ListenableBuilder(
          listenable: cart,
          builder: (context, _) {
            final item = cart.item;
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 8, 8, 0),
                  child: Row(
                    children: [
                      const Expanded(
                        child: Text(
                          'Your Cart',
                          style: TextStyle(
                            fontFamily: AppText.display,
                            fontSize: 26,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: 'Close cart',
                        onPressed: onClose,
                        icon: const SvgIcon(AppIcons.close, size: 20),
                      ),
                    ],
                  ),
                ),
                const Padding(
                  padding: EdgeInsets.fromLTRB(20, 12, 20, 0),
                  child: GradientDivider(),
                ),
                Expanded(
                  child: AnimatedSwitcher(
                    duration: const Duration(milliseconds: 250),
                    child: item == null
                        ? _EmptyCart(key: const ValueKey('empty'), onClose: onClose)
                        : _CartContents(key: const ValueKey('full'), item: item, cart: cart, onClose: onClose),
                  ),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _EmptyCart extends StatelessWidget {
  const _EmptyCart({super.key, required this.onClose});

  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(32),
        child: Column(
          children: [
            const Icon(Icons.shopping_bag_outlined, size: 72, color: AppColors.greyLight),
            const SizedBox(height: 20),
            const Text(
              "There's nothing in your cart",
              textAlign: TextAlign.center,
              style: TextStyle(fontFamily: AppText.display, fontSize: 20, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 24),
            CsButton(
              label: 'Explore products',
              onPressed: () => InAppLinks.open(context, SiteContent.productsUrl),
            ),
          ],
        ),
      ),
    );
  }
}

class _CartContents extends StatelessWidget {
  const _CartContents({super.key, required this.item, required this.cart, required this.onClose});

  final CartItem item;
  final CartViewModel cart;
  final VoidCallback onClose;

  void _viewOrder(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      backgroundColor: AppColors.white,
      builder: (context) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                'Order summary',
                style: TextStyle(fontFamily: AppText.display, fontSize: 22, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 16),
              _SummaryRow(label: 'Sentinel ${item.bundle.name}', value: '\$${item.unitPrice.toStringAsFixed(2)}'),
              _SummaryRow(label: 'Devices', value: '× ${item.quantity}'),
              _SummaryRow(label: 'Billing', value: item.termLabel.replaceFirst('per endpoint / ', '')),
              const Divider(height: 24),
              _SummaryRow(label: 'Subtotal', value: '\$${item.total.toStringAsFixed(2)}', bold: true),
              const SizedBox(height: 8),
              Text(
                'Taxes are calculated at checkout.',
                style: AppText.small.copyWith(color: AppColors.grey),
              ),
              const SizedBox(height: 20),
              CsButton(
                label: 'Review plan details',
                expand: true,
                padding: const EdgeInsets.symmetric(vertical: 12),
                onPressed: () => InAppLinks.open(context, '${SiteContent.base}/products/'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final max = cart.maxFor(item.bundle);
    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 24),
      children: [
        Row(
          children: [
            const SvgIcon(AppIcons.productAdded, size: 20),
            const SizedBox(width: 8),
            Text(
              'Added to Cart',
              style: AppText.eyebrow.copyWith(color: const Color(0xFF16A34A)),
            ),
          ],
        ),
        const SizedBox(height: 20),
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: AppColors.surface,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 56,
                height: 56,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(color: AppColors.white, borderRadius: BorderRadius.circular(10)),
                child: SvgIcon(_iconFor(item.bundle.id), size: 36),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Sentinel ${item.bundle.name}',
                      style: const TextStyle(fontFamily: AppText.display, fontSize: 18, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      '\$${item.unitPrice.toStringAsFixed(2)}',
                      style: const TextStyle(
                        fontFamily: AppText.display,
                        fontSize: 18,
                        fontWeight: FontWeight.w700,
                        color: AppColors.red,
                      ),
                    ),
                    Text(item.termLabel, style: AppText.small.copyWith(color: AppColors.grey, fontSize: 12)),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        _StepButton(label: '-', onTap: cart.decrement, semantic: 'Decrease quantity'),
                        Container(
                          width: 48,
                          alignment: Alignment.center,
                          child: Text(
                            '${item.quantity}',
                            style: const TextStyle(fontFamily: AppText.body, fontSize: 16, fontWeight: FontWeight.w700),
                          ),
                        ),
                        _StepButton(
                          label: '+',
                          onTap: item.quantity >= max ? null : cart.increment,
                          semantic: 'Increase quantity',
                        ),
                        const Spacer(),
                        IconButton(
                          tooltip: 'Remove from cart',
                          onPressed: cart.remove,
                          icon: const SvgIcon(AppIcons.delete, size: 20),
                        ),
                      ],
                    ),
                    if (item.bundle.id == 'falcon-go' && item.quantity >= max)
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: Text(
                          SiteContent.footnoteGo,
                          style: AppText.small.copyWith(color: AppColors.red, fontSize: 12),
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 24),
        CsButton(
          label: 'View Order (${item.quantity})',
          expand: true,
          padding: const EdgeInsets.symmetric(vertical: 12),
          onPressed: () => _viewOrder(context),
        ),
        const SizedBox(height: 12),
        CsButton(
          label: 'Continue Shopping',
          variant: CsButtonVariant.outlineDark,
          expand: true,
          padding: const EdgeInsets.symmetric(vertical: 12),
          onPressed: onClose,
        ),
      ],
    );
  }

  static String _iconFor(String id) => switch (id) {
        'falcon-pro' => AppIcons.falconPro,
        'falcon-enterprise' => AppIcons.falconEnterprise,
        _ => AppIcons.falconGo,
      };
}

class _StepButton extends StatelessWidget {
  const _StepButton({required this.label, required this.onTap, required this.semantic});

  final String label;
  final VoidCallback? onTap;
  final String semantic;

  @override
  Widget build(BuildContext context) {
    final enabled = onTap != null;
    return Semantics(
      button: true,
      enabled: enabled,
      label: semantic,
      excludeSemantics: true,
      child: InkWell(
        onTap: onTap,
        customBorder: const CircleBorder(),
        child: Container(
          width: 32,
          height: 32,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            border: Border.all(color: enabled ? AppColors.black : AppColors.divider),
          ),
          child: Text(
            label,
            style: TextStyle(
              fontFamily: AppText.body,
              fontSize: 18,
              fontWeight: FontWeight.w600,
              height: 1,
              color: enabled ? AppColors.black : AppColors.divider,
            ),
          ),
        ),
      ),
    );
  }
}

class _SummaryRow extends StatelessWidget {
  const _SummaryRow({required this.label, required this.value, this.bold = false});

  final String label;
  final String value;
  final bool bold;

  @override
  Widget build(BuildContext context) {
    final style = TextStyle(
      fontFamily: AppText.body,
      fontSize: 16,
      fontWeight: bold ? FontWeight.w700 : FontWeight.w500,
    );
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        children: [
          Expanded(child: Text(label, style: style)),
          Text(value, style: style),
        ],
      ),
    );
  }
}
