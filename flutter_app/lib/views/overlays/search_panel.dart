import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../common/svg_icon.dart';

/// Site search: filters every navigation, utility and footer link on the
/// page as the user types.
class SearchPanel extends StatefulWidget {
  const SearchPanel({super.key});

  @override
  State<SearchPanel> createState() => _SearchPanelState();
}

class _SearchPanelState extends State<SearchPanel> {
  final TextEditingController _query = TextEditingController();
  final FocusNode _focus = FocusNode();
  final List<NavLink> _index = SiteContent.searchIndex;

  static const List<String> _popular = [
    'Visual Engine',
    'Physiological rPPG',
    'Audio Forensics',
    'Sentinel Complete',
    'Pricing',
  ];

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _focus.requestFocus();
    });
  }

  @override
  void dispose() {
    _query.dispose();
    _focus.dispose();
    super.dispose();
  }

  List<NavLink> _results(String q) {
    final term = q.trim().toLowerCase();
    if (term.isEmpty) return const [];
    return _index
        .where((l) =>
            l.title.toLowerCase().contains(term) || (l.description?.toLowerCase().contains(term) ?? false))
        .take(30)
        .toList();
  }

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: AppColors.white,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
            child: TextField(
              controller: _query,
              focusNode: _focus,
              textInputAction: TextInputAction.search,
              style: const TextStyle(fontFamily: AppText.body, fontSize: 18, fontWeight: FontWeight.w500),
              decoration: InputDecoration(
                hintText: 'Search BioSentinel',
                hintStyle: const TextStyle(color: AppColors.greyLight, fontWeight: FontWeight.w400),
                prefixIcon: const Padding(
                  padding: EdgeInsets.all(12),
                  child: SvgIcon(AppIcons.search, size: 20),
                ),
                suffixIcon: ValueListenableBuilder<TextEditingValue>(
                  valueListenable: _query,
                  builder: (context, v, _) => v.text.isEmpty
                      ? const SizedBox.shrink()
                      : IconButton(
                          tooltip: 'Clear search',
                          onPressed: _query.clear,
                          icon: const SvgIcon(AppIcons.close, size: 14),
                        ),
                ),
                enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: const BorderSide(color: AppColors.black),
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: const BorderSide(color: AppColors.red, width: 1.5),
                ),
              ),
            ),
          ),
          Expanded(
            child: ValueListenableBuilder<TextEditingValue>(
              valueListenable: _query,
              builder: (context, value, _) {
                final results = _results(value.text);
                if (value.text.trim().isEmpty) {
                  return ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      const Text('Popular searches', style: AppText.eyebrow),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final p in _popular)
                            ActionChip(
                              label: Text(p),
                              labelStyle: const TextStyle(fontFamily: AppText.body, fontWeight: FontWeight.w600),
                              backgroundColor: AppColors.surface,
                              side: const BorderSide(color: AppColors.divider),
                              onPressed: () {
                                _query.text = p;
                                _query.selection = TextSelection.collapsed(offset: p.length);
                              },
                            ),
                        ],
                      ),
                    ],
                  );
                }
                if (results.isEmpty) {
                  return Padding(
                    padding: const EdgeInsets.all(24),
                    child: Text(
                      'No results for “${value.text.trim()}”.',
                      style: AppText.paragraph.copyWith(color: AppColors.grey),
                    ),
                  );
                }
                return ListView.separated(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  itemCount: results.length,
                  separatorBuilder: (_, _) => const Divider(indent: 16, endIndent: 16),
                  itemBuilder: (context, i) {
                    final r = results[i];
                    return ListTile(
                      leading: r.icon != null ? SvgIcon(r.icon!, size: 28) : null,
                      title: Text(
                        r.title,
                        style: const TextStyle(fontFamily: AppText.display, fontWeight: FontWeight.w700),
                      ),
                      subtitle: r.description == null
                          ? null
                          : Text(r.description!, maxLines: 2, overflow: TextOverflow.ellipsis),
                      trailing: const SvgIcon(AppIcons.chevronRightRed, width: 7, height: 12),
                      onTap: () => InAppLinks.open(context, r.url),
                    );
                  },
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}
