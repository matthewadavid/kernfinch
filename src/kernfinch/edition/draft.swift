import Foundation
import FoundationModels

@available(macOS 26.0, *)
@Generable
struct Proposal {
    @Guide(description: "Select exactly one template key from the supplied catalog", .anyOf(["hearth", "pocket", "serial", "gothic", "letters", "storybook", "bedtime", "picture-trail", "fable", "wonder", "expedition", "nightfall", "quest", "gazetteer", "encounter", "campaign", "rules", "investigation", "bestiary", "field-notes", "portraits", "roster", "adversary", "field-manual", "handbook", "dictionary", "atlas", "feature", "journal", "dispatch", "portfolio"]))
    var key: String
    @Guide(description: "Pick an opening ornament", .anyOf(["arch","banner","spine","crest","bar","folio","frame","steps","plain","rail"]))
    var opener: String
    @Guide(description: "Title alignment", .anyOf(["left","center","right"]))
    var alignment: String
    @Guide(description: "Rule below a chapter title", .anyOf(["split","twin","dash","full","gems","none","step"]))
    var divider: String
    @Guide(description: "Prose columns. Choose one unless a dense reference or requested.", .range(1...2))
    var columns: Int
    @Guide(description: "Inset before chapter heading in points", .range(0...58))
    var space: Int
    @Guide(description: "Style of running heads and page numbers", .anyOf(["quiet","classic","indexed","editorial"]))
    var style: String
}

if #available(macOS 26.0, *) {
    guard SystemLanguageModel.default.isAvailable else {print("Unavailable"); exit(2)}
    let session = LanguageModelSession(instructions: "You design professional book layouts. Choose a layout from the catalog following the editorial brief. Never produce manuscript text.")
    let prompt = String(decoding: FileHandle.standardInput.readDataToEndOfFile(), as: UTF8.self)
    let result = try await session.respond(to: prompt, generating: Proposal.self, options: GenerationOptions(sampling: .greedy))
    print(result.content.generatedContent.jsonString)
} else { exit(2) }
